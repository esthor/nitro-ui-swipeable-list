internal import Foundation
internal import NitroModules
internal import QuartzCore
internal import NitroUIRenderer
internal import UIKit

/// A swipeable row: recognizes horizontal swipes, slides its foreground and plays the
/// foreground's animations, all on the main thread. JavaScript makes every decision,
/// synchronously, from inside the touch and animation callbacks.
final class HybridSwipeableRowHost: HybridSwipeableRowHostSpec {
  typealias AllowedChildrenType = any View

  /// The row whose swipe is in progress. Only one row swipes at a time, as only one view
  /// holds React Native's touch responder at a time and the original row never yields it.
  private static weak var swipingRow: HybridSwipeableRowHost?

  let view = SwipeableRowView()
  let layoutNode = LayoutNode()
  var parentReference: (any HybridViewSpec)?
  var gestureRecognizers: [any HybridGestureRecognizerSpec] = []

  private let recognizer = SwipeRecognizer()
  private let recognizerTarget = SwipeRecognizerTarget()
  private var onSwipe: (any Callback<(SwipePhase, Double, Double, Double), Void>)?

  private weak var foreground: UIView?
  /// The foreground's offset at rest: where it is, or where its animation ends.
  private var modelLeft = 0.0
  private var animation: ForegroundAnimation?

  private weak var lockedScrollView: UIScrollView?
  /// Whether the current swipe has asked to lock its list. A swipe asks on every move, as the
  /// original row does, but only the first request takes the lock, so a newer decision made
  /// during the swipe, such as turning scrolling back on, stands until the next swipe.
  private var hasRequestedLockDuringSwipe = false
  /// Watches the locked scroll view's `isScrollEnabled`. Anything else that sets it while the
  /// lock is held makes a newer decision, which the release must not undo.
  private var lockObservation: NSKeyValueObservation?
  private var onEnclosingScroll: (any Callback<(), Void>)?
  private var scrollObservation: NSKeyValueObservation?
  /// Watch every enclosing scroll view from the moment a touch goes down until the
  /// recognizer resets, whether or not `onEnclosingScroll` is set.
  private var touchScrollObservations: [NSKeyValueObservation] = []
  /// Where each enclosing scroll view was when the current touch went down.
  private var scrollPositionsAtTouchDown: [ScrollPosition] = []
  /// Whether any enclosing scroll view has moved since the current touch went down.
  private var hasEnclosingScrollMovedDuringTouch = false

  override init() throws {
    try super.init()
    recognizer.addTarget(recognizerTarget, action: #selector(SwipeRecognizerTarget.handle(_:)))
    recognizer.delegate = recognizerTarget
    recognizer.onTouchDown = { [weak self] in
      self?.startWatchingEnclosingScrolls()
    }
    recognizer.onReset = { [weak self] in
      self?.stopWatchingEnclosingScrolls()
      self?.endSwipe()
    }
    recognizerTarget.host = self
    recognizer.isEnabled = false
    view.addGestureRecognizer(recognizer)
    view.onWindowChange = { [weak self] in
      self?.updateScrollObservation()
    }
  }

  func dispose() {
    clearSwipeHandlers()
    onEnclosingScroll = nil
    updateScrollObservation()
    stopWatchingEnclosingScrolls()
  }

  // MARK: Layout direction

  var isRTL: Bool {
    UIView.userInterfaceLayoutDirection(for: view.semanticContentAttribute) == .rightToLeft
  }

  // MARK: Swipes

  func setSwipeHandlers(
    shouldBegin: any Callback<(Double, Double), Bool>,
    onSwipe: any Callback<(SwipePhase, Double, Double, Double), Void>
  ) throws {
    recognizer.shouldBegin = { [weak self] dx, dy in
      // An enclosing list that has scrolled at any point during this touch keeps it, even
      // if it has since scrolled back, as the original's scroll view refuses to hand over
      // a touch once it has scrolled. Another row's swipe in progress keeps it too.
      guard let self, !self.enclosingScrollMovedDuringTouch() else {
        return false
      }
      if let swipingRow = HybridSwipeableRowHost.swipingRow, swipingRow !== self {
        return false
      }
      let begins: Bool
      do {
        begins = try shouldBegin.callSync((Double(dx), Double(dy)))
      } catch {
        UIErrorHandler.report(error)
        return false
      }
      // Claim the swipe now: another row may be asked about a move in the same event, before
      // this recognizer's action reports that the swipe began.
      if begins {
        HybridSwipeableRowHost.swipingRow = self
        self.hasRequestedLockDuringSwipe = false
      }
      return begins
    }
    self.onSwipe = onSwipe
    recognizer.isEnabled = true
  }

  func clearSwipeHandlers() {
    recognizer.isEnabled = false
    recognizer.shouldBegin = nil
    onSwipe = nil
    endSwipe()
    unlockEnclosingScrollView()
  }

  fileprivate func handle(_ recognizer: SwipeRecognizer) {
    let phase: SwipePhase
    switch recognizer.state {
    case .began:
      phase = .began
    case .changed:
      phase = .changed
    case .ended:
      phase = .ended
    case .cancelled:
      phase = .cancelled
    default:
      return
    }
    guard let onSwipe else {
      return
    }
    do {
      try onSwipe.callSync((phase, Double(recognizer.dx), Double(recognizer.dy), Double(recognizer.vx)))
    } catch {
      UIErrorHandler.report(error)
    }
    // Release the lock even if JavaScript threw before unlocking, or stopped asking for it.
    if phase == .ended || phase == .cancelled {
      endSwipe()
      unlockEnclosingScrollView()
    }
  }

  private var isSwiping: Bool {
    HybridSwipeableRowHost.swipingRow === self
  }

  /// Lets another row swipe, and the next swipe lock the list again. Runs when the swipe ends
  /// or is cancelled, when the handlers are cleared, and when the recognizer resets, which
  /// also covers a swipe that was accepted but never began.
  private func endSwipe() {
    if isSwiping {
      HybridSwipeableRowHost.swipingRow = nil
    }
    hasRequestedLockDuringSwipe = false
  }

  /// Whether `other` is the pan of a scroll view the row is in. The row follows the touch
  /// alongside it, as the original row's pan responder does: it doesn't block native
  /// responders, so a row on its own leaves the scroll views around it free to scroll.
  /// A list's row stops its list by locking it.
  fileprivate func isEnclosingScrollPan(_ other: UIGestureRecognizer) -> Bool {
    guard let scrollView = other.view as? UIScrollView, other === scrollView.panGestureRecognizer else {
      return false
    }
    return view.isDescendant(of: scrollView)
  }

  // MARK: Foreground

  func setForeground(view: (any HybridViewSpec)?) throws {
    let next = view?.view
    if next === foreground {
      return
    }
    if animation != nil {
      modelLeft = currentLeft(at: CACurrentMediaTime())
      cancelAnimation()
    }
    if let previous = foreground {
      apply(left: 0, to: previous)
    }
    foreground = next
    if let next {
      apply(left: modelLeft, to: next)
    }
  }

  var foregroundLeft: Double {
    currentLeft(at: CACurrentMediaTime())
  }

  func setForegroundLeft(left: Double) throws {
    guard left.isFinite else {
      throw RuntimeError("SwipeableRowHost.setForegroundLeft(\(left)): the offset must be a finite number.")
    }
    cancelAnimation()
    modelLeft = left
    applyModelLeft()
  }

  func animateForeground(to: Double, frames: [Double], onEnd: any Callback<(), Void>) throws {
    guard to.isFinite, frames.allSatisfy(\.isFinite) else {
      throw RuntimeError("SwipeableRowHost.animateForeground: the target and frames must be finite numbers.")
    }
    let now = CACurrentMediaTime()
    let from = currentLeft(at: now)
    cancelAnimation()
    modelLeft = to
    let end = ForegroundAnimationEnd(host: self, onEnd: onEnd)
    guard frames.count >= 2, let foreground else {
      // Nothing to play: jump to the end, and finish after the current call returns, as an animation would.
      applyModelLeft()
      animation = ForegroundAnimation(from: to, to: to, frames: [1], start: now, end: end)
      DispatchQueue.main.async { [weak self] in
        self?.finish(end)
      }
      return
    }
    animation = ForegroundAnimation(from: from, to: to, frames: frames, start: now, end: end)
    applyModelLeft()
    let keyframes = CAKeyframeAnimation(keyPath: "transform.translation.x")
    keyframes.values = frames.map { NSNumber(value: from + (to - from) * $0) }
    keyframes.calculationMode = .linear
    keyframes.duration = Double(frames.count - 1) / ForegroundAnimation.framesPerSecond
    keyframes.beginTime = foreground.layer.convertTime(now, from: nil)
    keyframes.fillMode = .backwards
    keyframes.isRemovedOnCompletion = true
    keyframes.delegate = end
    foreground.layer.add(keyframes, forKey: ForegroundAnimation.key)
  }

  func stopForegroundAnimation() -> Double {
    if animation != nil {
      modelLeft = currentLeft(at: CACurrentMediaTime())
      cancelAnimation()
      applyModelLeft()
    }
    return modelLeft
  }

  fileprivate func finish(_ end: ForegroundAnimationEnd) {
    guard animation?.end === end else {
      return
    }
    animation = nil
    do {
      try end.onEnd.callSync(())
    } catch {
      UIErrorHandler.report(error)
    }
  }

  private func currentLeft(at time: CFTimeInterval) -> Double {
    guard let animation else {
      return modelLeft
    }
    return animation.value(at: time)
  }

  /// Drops the animation in flight without finishing it. The caller sets the model.
  private func cancelAnimation() {
    guard animation != nil else {
      return
    }
    animation = nil
    foreground?.layer.removeAnimation(forKey: ForegroundAnimation.key)
  }

  private func applyModelLeft() {
    if let foreground {
      apply(left: modelLeft, to: foreground)
    }
  }

  private func apply(left: Double, to view: UIView) {
    var transform = view.layer.transform
    transform.m41 = CGFloat(left)
    if CATransform3DEqualToTransform(view.layer.transform, transform) {
      return
    }
    CATransaction.begin()
    CATransaction.setDisableActions(true)
    view.layer.transform = transform
    CATransaction.commit()
  }

  // MARK: Enclosing scroll view

  func setEnclosingScrollEnabled(enabled: Bool) {
    if enabled {
      unlockEnclosingScrollView()
      return
    }
    if isSwiping {
      if hasRequestedLockDuringSwipe {
        return
      }
      hasRequestedLockDuringSwipe = true
    }
    guard lockedScrollView == nil, let scrollView = enclosingScrollView(), scrollView.isScrollEnabled else {
      return
    }
    scrollView.isScrollEnabled = false
    lockedScrollView = scrollView
    lockObservation = scrollView.observe(\.isScrollEnabled) { [weak self] _, _ in
      MainActor.assumeIsolated {
        self?.dropEnclosingScrollLock()
      }
    }
  }

  func setOnEnclosingScroll(onScroll: (any Callback<(), Void>)?) {
    onEnclosingScroll = onScroll
    updateScrollObservation()
  }

  /// Turns the locked scroll view's scrolling back on, unless something else has set it
  /// since the lock was taken.
  private func unlockEnclosingScrollView() {
    let scrollView = lockedScrollView
    dropEnclosingScrollLock()
    scrollView?.isScrollEnabled = true
  }

  /// Forgets the lock, leaving the scroll view's scrolling as it is.
  private func dropEnclosingScrollLock() {
    lockObservation?.invalidate()
    lockObservation = nil
    lockedScrollView = nil
  }

  private func enclosingScrollView() -> UIScrollView? {
    enclosingScrollViews().first
  }

  /// The scroll views the row is in, innermost first.
  private func enclosingScrollViews() -> [UIScrollView] {
    var scrollViews: [UIScrollView] = []
    var ancestor = view.superview
    while let current = ancestor {
      if let scrollView = current as? UIScrollView {
        scrollViews.append(scrollView)
      }
      ancestor = current.superview
    }
    return scrollViews
  }

  /// Starts watching the enclosing scroll views, outer as well as inner, for a touch that
  /// has just gone down.
  private func startWatchingEnclosingScrolls() {
    stopWatchingEnclosingScrolls()
    let scrollViews = enclosingScrollViews()
    scrollPositionsAtTouchDown = scrollViews.map { ScrollPosition(scrollView: $0, offset: $0.contentOffset) }
    touchScrollObservations = scrollViews.map { scrollView in
      scrollView.observe(\.contentOffset, options: [.old, .new]) { [weak self] _, change in
        guard change.oldValue != change.newValue else {
          return
        }
        MainActor.assumeIsolated {
          self?.hasEnclosingScrollMovedDuringTouch = true
        }
      }
    }
  }

  private func stopWatchingEnclosingScrolls() {
    for observation in touchScrollObservations {
      observation.invalidate()
    }
    touchScrollObservations = []
    scrollPositionsAtTouchDown = []
    hasEnclosingScrollMovedDuringTouch = false
  }

  /// Whether any enclosing scroll view has moved since the current touch went down, even
  /// if it has since come back. Once it has, the answer stays yes for the rest of the touch.
  /// The observers see every change made through `contentOffset`; comparing offsets with
  /// those at touch-down also catches a move made without a change notification.
  private func enclosingScrollMovedDuringTouch() -> Bool {
    if !hasEnclosingScrollMovedDuringTouch {
      hasEnclosingScrollMovedDuringTouch = scrollPositionsAtTouchDown.contains { position in
        guard let scrollView = position.scrollView else {
          return false
        }
        return scrollView.contentOffset != position.offset
      }
    }
    return hasEnclosingScrollMovedDuringTouch
  }

  private func updateScrollObservation() {
    scrollObservation?.invalidate()
    scrollObservation = nil
    guard onEnclosingScroll != nil, view.window != nil, let scrollView = enclosingScrollView() else {
      return
    }
    scrollObservation = scrollView.observe(\.contentOffset, options: [.old, .new]) { [weak self] _, change in
      guard change.oldValue != change.newValue else {
        return
      }
      MainActor.assumeIsolated {
        self?.enclosingScrollViewDidScroll()
      }
    }
  }

  private func enclosingScrollViewDidScroll() {
    guard let onEnclosingScroll else {
      return
    }
    do {
      try onEnclosingScroll.callSync(())
    } catch {
      UIErrorHandler.report(error)
    }
  }
}

/// The row's view. Reports window changes so the row can follow the scroll view it's in.
final class SwipeableRowView: UIView {
  var onWindowChange: (() -> Void)?

  override func didMoveToWindow() {
    super.didMoveToWindow()
    onWindowChange?()
  }
}

/// An enclosing scroll view's offset at a moment, held without keeping the view alive.
private struct ScrollPosition {
  weak var scrollView: UIScrollView?
  let offset: CGPoint
}

/// An animation of the foreground, tracked so its current value is known exactly.
private struct ForegroundAnimation {
  static let key = "swipeableRowForeground"
  static let framesPerSecond = 60.0

  let from: Double
  let to: Double
  let frames: [Double]
  let start: CFTimeInterval
  let end: ForegroundAnimationEnd

  /// The foreground's offset at `time`: the frames played one per 1/60 s, linearly interpolated.
  func value(at time: CFTimeInterval) -> Double {
    let position = (time - start) * Self.framesPerSecond
    let last = frames.count - 1
    let progress: Double
    if position <= 0 || last <= 0 {
      progress = frames[0]
    } else if position >= Double(last) {
      progress = frames[last]
    } else {
      let index = Int(position.rounded(.down))
      let fraction = position - Double(index)
      progress = frames[index] + (frames[index + 1] - frames[index]) * fraction
    }
    return from + (to - from) * progress
  }
}

/// Finishes an animation when Core Animation ends it on its own.
private final class ForegroundAnimationEnd: NSObject, CAAnimationDelegate {
  weak var host: HybridSwipeableRowHost?
  let onEnd: any Callback<(), Void>

  init(host: HybridSwipeableRowHost, onEnd: any Callback<(), Void>) {
    self.host = host
    self.onEnd = onEnd
  }

  func animationDidStop(_ animation: CAAnimation, finished: Bool) {
    // The host drops an animation before removing it, so only an animation that ended
    // on its own, or that the system removed, still belongs to the host here.
    host?.finish(self)
  }
}

private final class SwipeRecognizerTarget: NSObject, UIGestureRecognizerDelegate {
  weak var host: HybridSwipeableRowHost?

  @objc func handle(_ recognizer: SwipeRecognizer) {
    host?.handle(recognizer)
  }

  func gestureRecognizer(
    _ gestureRecognizer: UIGestureRecognizer,
    shouldRecognizeSimultaneouslyWith other: UIGestureRecognizer
  ) -> Bool {
    host?.isEnclosingScrollPan(other) ?? false
  }
}
