import XCTest

/// Plays the same touches on whichever inbox app is running, so the apps are compared on
/// identical input. The host launches the app first and passes its bundle identifier in
/// `BENCH_BUNDLE_ID` (set as `TEST_RUNNER_BENCH_BUNDLE_ID` for `xcodebuild`).
///
/// Positions come from the "Inbox" header, which both apps lay out the same way: an 80-point
/// header with the title centred below 10 points of padding, then 80-point rows.
///
/// Touches are placed from SpringBoard's screen rather than the app's. Before each gesture,
/// XCUITest snapshots the application a coordinate belongs to and waits for it to idle; for
/// the app under test, that is a burst of the app's CPU before every gesture, longer for an app
/// with more to snapshot, which would be counted in its numbers and would pace the apps' gestures
/// differently. SpringBoard's screen has the same origin and size, and the touches still go to
/// the app in front.
final class SwipeBench: XCTestCase {
  private var app: XCUIApplication!
  private let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
  private var width: CGFloat = 0
  private var height: CGFloat = 0
  private var firstRowTop: CGFloat = 0

  override func setUpWithError() throws {
    continueAfterFailure = false
    let bundleID = try XCTUnwrap(ProcessInfo.processInfo.environment["BENCH_BUNDLE_ID"], "Set BENCH_BUNDLE_ID.")
    app = XCUIApplication(bundleIdentifier: bundleID)
    app.activate()
    let header = app.staticTexts["Inbox"]
    XCTAssertTrue(header.waitForExistence(timeout: 60), "The app never showed its Inbox header.")
    let window = app.windows.firstMatch.frame
    width = window.width
    height = window.height
    firstRowTop = header.frame.midY - 45 + 80
    // Let the accessibility query's work finish before anything is measured.
    Thread.sleep(forTimeInterval: 1.5)
  }

  /// Flings the list down and back up.
  func testScroll() {
    mark("scroll-start")
    for _ in 0..<8 {
      drag(from: CGPoint(x: width * 0.5, y: height * 0.8), to: CGPoint(x: width * 0.5, y: height * 0.35), velocity: 2500)
      Thread.sleep(forTimeInterval: 0.6)
    }
    for _ in 0..<8 {
      drag(from: CGPoint(x: width * 0.5, y: height * 0.35), to: CGPoint(x: width * 0.5, y: height * 0.8), velocity: 2500)
      Thread.sleep(forTimeInterval: 0.6)
    }
    Thread.sleep(forTimeInterval: 2)
    mark("scroll-end")
  }

  /// Opens rows one after another, each closing the last, then closes the open row by swiping
  /// it back, twice over. Finally opens a row and scrolls, which closes it.
  func testSwipe() {
    mark("swipe-start")
    for _ in 0..<2 {
      for row in 0..<6 {
        openRow(row)
        Thread.sleep(forTimeInterval: 0.6)
      }
      closeRow(5)
      Thread.sleep(forTimeInterval: 0.6)
    }
    openRow(2)
    Thread.sleep(forTimeInterval: 0.6)
    drag(from: CGPoint(x: width * 0.5, y: height * 0.8), to: CGPoint(x: width * 0.5, y: height * 0.6), velocity: 800)
    Thread.sleep(forTimeInterval: 1.5)
    mark("swipe-end")
  }

  /// Drags a row slowly open and closed, so the row has to follow the finger on every frame.
  func testDrag() {
    mark("drag-start")
    for row in [1, 3] {
      let y = rowCenter(row)
      drag(from: CGPoint(x: width * 0.85, y: y), to: CGPoint(x: width * 0.85 - 200, y: y), velocity: 120, hold: 0.3)
      Thread.sleep(forTimeInterval: 0.8)
      drag(from: CGPoint(x: width * 0.85 - 200, y: y), to: CGPoint(x: width * 0.85, y: y), velocity: 120, hold: 0.3)
      Thread.sleep(forTimeInterval: 0.8)
    }
    mark("drag-end")
  }

  /// Plays the touches a row shares with its list, for a side-by-side look at how each app
  /// answers them rather than for numbers. A swipe opens a row and another closes it. A vertical
  /// drag scrolls the list. Then a drag goes up the screen and sideways at once, three points up
  /// for each one sideways, so the list starts scrolling before the touch has gone far enough
  /// sideways to swipe: the list keeps the touch, and no row opens.
  func testHandoff() {
    mark("handoff-start")
    openRow(1)
    Thread.sleep(forTimeInterval: 1.5)
    closeRow(1)
    Thread.sleep(forTimeInterval: 1.5)
    drag(from: CGPoint(x: width * 0.5, y: height * 0.8), to: CGPoint(x: width * 0.5, y: height * 0.5), velocity: 600)
    Thread.sleep(forTimeInterval: 1.5)
    let y = rowCenter(4)
    drag(from: CGPoint(x: width * 0.85, y: y), to: CGPoint(x: width * 0.85 - 100, y: y - 300), velocity: 300, hold: 0.5)
    Thread.sleep(forTimeInterval: 2)
    mark("handoff-end")
  }

  /// Does nothing, for the apps' resting CPU and memory.
  func testIdle() {
    mark("idle-start")
    Thread.sleep(forTimeInterval: 8)
    mark("idle-end")
  }

  private func openRow(_ row: Int) {
    let y = rowCenter(row)
    drag(from: CGPoint(x: width * 0.85, y: y), to: CGPoint(x: width * 0.85 - 240, y: y), velocity: 900)
  }

  private func closeRow(_ row: Int) {
    let y = rowCenter(row)
    drag(from: CGPoint(x: width * 0.85 - 240, y: y), to: CGPoint(x: width * 0.85, y: y), velocity: 900)
  }

  private func rowCenter(_ row: Int) -> CGFloat {
    firstRowTop + CGFloat(row) * 80 + 40
  }

  private func drag(from start: CGPoint, to end: CGPoint, velocity: CGFloat, hold: TimeInterval = 0) {
    let origin = springboard.coordinate(withNormalizedOffset: .zero)
    let from = origin.withOffset(CGVector(dx: start.x, dy: start.y))
    let to = origin.withOffset(CGVector(dx: end.x, dy: end.y))
    from.press(forDuration: 0.05, thenDragTo: to, withVelocity: XCUIGestureVelocity(velocity), thenHoldForDuration: hold)
  }

  private func mark(_ name: String) {
    print(String(format: "BENCH_MARK %@ %.6f", name, Date().timeIntervalSince1970))
  }
}
