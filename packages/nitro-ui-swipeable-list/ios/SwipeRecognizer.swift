internal import UIKit
internal import UIKit.UIGestureRecognizerSubclass

/// Recognizes a swipe the way the original row's pan responder does.
///
/// It follows the first finger only. On every move it asks `shouldBegin` with the
/// distance from where the touch went down; once that returns `true`, the swipe begins
/// and its distances are measured from that point instead. Its velocity is the speed of
/// the latest move, in points per millisecond, except on the first move, where it is 0:
/// the pan responder measures that move's speed over the time since the device started,
/// which makes it negligible. When the finger lifts, the swipe ends with the distances
/// and velocity of its last move.
final class SwipeRecognizer: UIGestureRecognizer {
  var shouldBegin: ((CGFloat, CGFloat) -> Bool)?
  /// Called when the recognizer starts following a new touch.
  var onTouchDown: (() -> Void)?
  /// Called whenever the recognizer resets, which it does once the touch it followed has
  /// lifted or been cancelled, or when it is disabled.
  var onReset: (() -> Void)?

  private(set) var dx: CGFloat = 0
  private(set) var dy: CGFloat = 0
  private(set) var vx: CGFloat = 0

  private weak var trackedTouch: UITouch?
  private var origin = CGPoint.zero
  private var lastTimestamp: TimeInterval?

  override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent) {
    super.touchesBegan(touches, with: event)
    for touch in touches {
      if trackedTouch == nil {
        trackedTouch = touch
        origin = touch.location(in: nil)
        lastTimestamp = nil
        dx = 0
        dy = 0
        vx = 0
        onTouchDown?()
      } else if touch !== trackedTouch {
        ignore(touch, for: event)
      }
    }
  }

  override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent) {
    super.touchesMoved(touches, with: event)
    guard let touch = trackedTouch, touches.contains(touch) else {
      return
    }
    let location = touch.location(in: nil)
    let nextDx = location.x - origin.x
    if let lastTimestamp {
      let elapsed = (touch.timestamp - lastTimestamp) * 1000
      if elapsed > 0 {
        vx = (nextDx - dx) / CGFloat(elapsed)
      }
    }
    dx = nextDx
    dy = location.y - origin.y
    lastTimestamp = touch.timestamp
    switch state {
    case .possible:
      if shouldBegin?(dx, dy) == true {
        // Like a granted pan responder, measure the swipe from where it was accepted.
        origin = location
        dx = 0
        dy = 0
        state = .began
      }
    case .began, .changed:
      state = .changed
    default:
      break
    }
  }

  override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent) {
    super.touchesEnded(touches, with: event)
    guard let touch = trackedTouch, touches.contains(touch) else {
      return
    }
    state = isSwiping ? .ended : .failed
  }

  override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent) {
    super.touchesCancelled(touches, with: event)
    guard let touch = trackedTouch, touches.contains(touch) else {
      return
    }
    state = isSwiping ? .cancelled : .failed
  }

  override func reset() {
    super.reset()
    trackedTouch = nil
    lastTimestamp = nil
    dx = 0
    dy = 0
    vx = 0
    onReset?()
  }

  private var isSwiping: Bool {
    state == .began || state == .changed
  }
}
