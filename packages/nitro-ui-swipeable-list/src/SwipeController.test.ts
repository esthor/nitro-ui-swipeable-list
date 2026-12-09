import { describe, expect, test } from 'bun:test'
import { sampleFrames } from './easing'
import {
  ON_MOUNT_BOUNCE_DELAY,
  ON_MOUNT_BOUNCE_DURATION,
  RIGHT_SWIPE_BOUNCE_BACK_DURATION,
  SWIPE_DURATION,
  SwipeController,
  type SwipeOptions,
  type SwipeSurface,
} from './SwipeController'

interface Animation {
  readonly to: number
  readonly frames: number[]
  readonly onEnd: () => void
}

/** Stands in for the native host: records what the controller asks of it. */
class FakeSurface implements SwipeSurface {
  public left = 0
  public active: Animation | undefined
  public readonly started: Animation[] = []

  public setLeft(left: number): void {
    this.active = undefined
    this.left = left
  }

  public animate(to: number, frames: number[], onEnd: () => void): void {
    const animation = { to: to, frames: frames, onEnd: onEnd }
    this.active = animation
    this.started.push(animation)
  }

  public stopAnimation(): void {
    this.active = undefined
  }

  /** Plays the animation in flight to its end, as the host does when it finishes on its own. */
  public finish(): void {
    const animation = this.active
    if (animation === undefined) {
      throw new Error('No animation is in flight.')
    }
    this.active = undefined
    this.left = animation.to
    animation.onEnd()
  }
}

function setUp(options: Partial<SwipeOptions> = {}) {
  const surface = new FakeSurface()
  const events: string[] = []
  const current: SwipeOptions = {
    isRTL: false,
    maxSwipeDistance: 240,
    onOpen: () => events.push('open'),
    onClose: () => events.push('close'),
    onSwipeStart: () => events.push('swipeStart'),
    onSwipeEnd: () => events.push('swipeEnd'),
    ...options,
  }
  const controller = new SwipeController(surface, () => current)
  return { surface: surface, events: events, controller: controller }
}

const gesture = (dx: number, vx = 0, dy = 0) => ({ dx: dx, dy: dy, vx: vx })

describe('capturing a touch', () => {
  test('takes horizontal moves past 10 points', () => {
    const { controller } = setUp()
    expect(controller.shouldCapture(gesture(-11))).toBe(true)
    expect(controller.shouldCapture(gesture(11))).toBe(true)
    expect(controller.shouldCapture(gesture(-10))).toBe(false)
    expect(controller.shouldCapture(gesture(5))).toBe(false)
  })

  test('leaves vertical moves to the list', () => {
    const { controller } = setUp()
    expect(controller.shouldCapture(gesture(-40, 0, 10))).toBe(false)
    expect(controller.shouldCapture(gesture(-40, 0, 9))).toBe(true)
    // Like the original, only downward travel counts.
    expect(controller.shouldCapture(gesture(-40, 0, -30))).toBe(true)
  })

  test('ignores right swipes from closed when they are prevented', () => {
    const { controller } = setUp({ preventSwipeRight: true })
    expect(controller.shouldCapture(gesture(20))).toBe(false)
    expect(controller.shouldCapture(gesture(-20))).toBe(true)
  })
})

describe('swiping left', () => {
  test('follows the finger, then opens past the threshold', () => {
    const { controller, surface, events } = setUp()
    controller.move(gesture(-20))
    controller.move(gesture(-50, -0.2))
    expect(surface.left).toBe(-50)
    controller.end(gesture(-50, -0.2))
    expect(events).toEqual(['swipeStart', 'swipeStart', 'open', 'swipeEnd'])
    expect(surface.active?.to).toBe(-240)
    // The remaining 190 points at the minimum finishing speed of 0.3 points per millisecond.
    expect(surface.active?.frames).toEqual(sampleFrames(190 / 0.3))
    surface.finish()
    expect(controller.restingLeft).toBe(-240)
  })

  test('settles back closed below the threshold', () => {
    const { controller, surface, events } = setUp()
    controller.move(gesture(-25))
    controller.end(gesture(-25))
    expect(events).toEqual(['swipeStart', 'swipeEnd'])
    expect(surface.active?.to).toBe(0)
    expect(surface.active?.frames).toEqual(sampleFrames(SWIPE_DURATION))
  })

  test('settles back open below the threshold when already open', () => {
    const { controller, surface } = setUp()
    controller.move(gesture(-100))
    controller.end(gesture(-100))
    surface.finish()
    controller.move(gesture(20))
    expect(surface.left).toBe(-220)
    controller.end(gesture(20))
    expect(surface.active?.to).toBe(-240)
    expect(surface.active?.frames).toEqual(sampleFrames(SWIPE_DURATION))
  })

  test('uses the per-row distance', () => {
    const { controller, surface } = setUp({ maxSwipeDistance: 120 })
    controller.move(gesture(-60))
    controller.end(gesture(-60))
    expect(surface.active?.to).toBe(-120)
  })
})

describe('closing', () => {
  test('a right swipe from open closes and reports it', () => {
    const { controller, surface, events } = setUp()
    controller.move(gesture(-100))
    controller.end(gesture(-100))
    surface.finish()
    events.length = 0
    controller.move(gesture(100))
    expect(surface.left).toBe(-140)
    controller.end(gesture(100))
    expect(events).toEqual(['swipeStart', 'close', 'swipeEnd'])
    expect(surface.active?.to).toBe(0)
  })

  test('a fast right flick closes even when short', () => {
    const { controller, surface, events } = setUp()
    controller.move(gesture(-100))
    controller.end(gesture(-100))
    surface.finish()
    events.length = 0
    controller.move(gesture(15, 0.5))
    controller.end(gesture(15, 0.5))
    expect(events).toEqual(['swipeStart', 'close', 'swipeEnd'])
    expect(surface.active?.to).toBe(0)
  })

  test('close() reports it and closeQuietly() does not', () => {
    const { controller, surface, events } = setUp()
    controller.close()
    expect(events).toEqual(['close'])
    expect(surface.active?.to).toBe(0)
    controller.closeQuietly()
    expect(events).toEqual(['close'])
  })
})

describe('swiping right from closed', () => {
  test('moves at a quarter of the finger, then bounces', () => {
    const { controller, surface, events } = setUp()
    controller.move(gesture(40))
    expect(surface.left).toBe(10)
    controller.end(gesture(40))
    // The original reports this as opening.
    expect(events).toEqual(['swipeStart', 'open', 'swipeEnd'])
    expect(surface.active?.to).toBe(-30)
    expect(surface.active?.frames).toEqual(sampleFrames(RIGHT_SWIPE_BOUNCE_BACK_DURATION))
    surface.finish()
    expect(surface.active?.to).toBe(0)
    expect(surface.active?.frames).toEqual(sampleFrames(RIGHT_SWIPE_BOUNCE_BACK_DURATION))
    surface.finish()
    expect(controller.restingLeft).toBe(0)
  })

  test('stops following past 120 points', () => {
    const { controller, surface, events } = setUp()
    controller.move(gesture(100))
    expect(surface.left).toBe(25)
    controller.move(gesture(130))
    expect(surface.left).toBe(25)
    expect(events).toEqual(['swipeStart'])
  })
})

describe('right to left', () => {
  test('opens to the right', () => {
    const { controller, surface } = setUp({ isRTL: true })
    controller.move(gesture(50))
    expect(surface.left).toBe(50)
    controller.end(gesture(50))
    expect(surface.active?.to).toBe(240)
  })

  test('bounces from a left swipe', () => {
    const { controller, surface } = setUp({ isRTL: true })
    controller.move(gesture(-40))
    expect(surface.left).toBe(-10)
    controller.end(gesture(-40))
    expect(surface.active?.to).toBe(30)
  })
})

describe('interrupting an animation', () => {
  test('a touch mid-bounce settles the bounce at once, as the original does', () => {
    const { controller, surface } = setUp()
    controller.move(gesture(40))
    controller.end(gesture(40))
    expect(surface.active?.to).toBe(-30)
    // The bounce, then the close it chains, both complete at once.
    controller.move(gesture(-20))
    expect(surface.active).toBeUndefined()
    expect(surface.started.map((animation) => animation.to)).toEqual([-30, 0])
    expect(controller.restingLeft).toBe(0)
    // The offset is computed from the position before the interruption.
    expect(surface.left).toBe(-20)
  })

  test('a short release goes back to where the row was opening', () => {
    const { controller, surface, events } = setUp()
    controller.move(gesture(-100))
    controller.end(gesture(-100))
    events.length = 0
    // Captured and released without another move, while the row is still opening.
    controller.begin()
    controller.end(gesture(0))
    expect(events).toEqual(['swipeEnd'])
    expect(surface.active?.to).toBe(-240)
    surface.finish()
    expect(controller.restingLeft).toBe(-240)
  })

  test('a short release goes back to where the row was closing', () => {
    const { controller, surface, events } = setUp()
    controller.move(gesture(-100))
    controller.end(gesture(-100))
    surface.finish()
    controller.move(gesture(100))
    controller.end(gesture(100))
    events.length = 0
    controller.begin()
    controller.end(gesture(5))
    expect(events).toEqual(['swipeEnd'])
    expect(surface.active?.to).toBe(0)
    surface.finish()
    expect(controller.restingLeft).toBe(0)
  })

  test('a stopped animation never finishes later', () => {
    const { controller, surface } = setUp()
    controller.move(gesture(-100))
    controller.end(gesture(-100))
    const stopped = surface.active
    controller.close()
    expect(controller.restingLeft).toBe(0)
    stopped?.onEnd()
    expect(controller.restingLeft).toBe(0)
  })
})

describe('recycling', () => {
  test('ignores the rest of a swipe that began before reset()', () => {
    const { controller, surface, events } = setUp()
    controller.begin()
    controller.move(gesture(-50))
    controller.reset()
    events.length = 0
    controller.move(gesture(-100))
    expect(surface.left).toBe(0)
    controller.end(gesture(-100))
    expect(surface.active).toBeUndefined()
    expect(events).toEqual([])
    // The next swipe is followed as usual.
    controller.begin()
    controller.move(gesture(-50))
    expect(surface.left).toBe(-50)
    expect(events).toEqual(['swipeStart'])
  })

  test('keeps ignoring that swipe through a second reset()', () => {
    const { controller, surface, events } = setUp()
    controller.begin()
    controller.move(gesture(-50))
    controller.reset()
    controller.reset()
    events.length = 0
    controller.move(gesture(-100))
    expect(surface.left).toBe(0)
    controller.end(gesture(-100))
    expect(surface.active).toBeUndefined()
    expect(events).toEqual([])
    controller.begin()
    controller.move(gesture(-50))
    expect(surface.left).toBe(-50)
  })

  test('reset() between swipes leaves the next one alone', () => {
    const { controller, surface } = setUp()
    controller.begin()
    controller.move(gesture(-50))
    controller.end(gesture(-50))
    controller.reset()
    controller.begin()
    controller.move(gesture(-40))
    expect(surface.left).toBe(-40)
  })

  test('reset() returns to closed and drops callbacks', () => {
    const { controller, surface, events } = setUp()
    controller.move(gesture(-100))
    controller.end(gesture(-100))
    const inFlight = surface.active
    events.length = 0
    controller.reset()
    expect(surface.left).toBe(0)
    expect(surface.active).toBeUndefined()
    inFlight?.onEnd()
    expect(controller.restingLeft).toBe(0)
    expect(events).toEqual([])
  })
})

describe('the mount bounce', () => {
  test('bounces after a delay', async () => {
    const { controller, surface } = setUp()
    controller.startMountBounce()
    expect(surface.active).toBeUndefined()
    await Bun.sleep(ON_MOUNT_BOUNCE_DELAY + 50)
    expect(surface.active?.to).toBe(-30)
    expect(surface.active?.frames).toEqual(sampleFrames(ON_MOUNT_BOUNCE_DURATION))
    surface.finish()
    expect(surface.active?.to).toBe(0)
  })

  test('a short release in either leg leaves the row closed', async () => {
    const { controller, surface, events } = setUp()
    controller.startMountBounce()
    await Bun.sleep(ON_MOUNT_BOUNCE_DELAY + 50)
    expect(surface.active?.to).toBe(-30)
    expect(controller.restingLeft).toBe(0)
    controller.begin()
    controller.end(gesture(0))
    expect(surface.active?.to).toBe(0)

    controller.startMountBounce()
    await Bun.sleep(ON_MOUNT_BOUNCE_DELAY + 50)
    // The first leg finishes, and the return leg starts from 30 points open.
    surface.finish()
    expect(surface.active?.to).toBe(0)
    controller.begin()
    controller.end(gesture(0))
    expect(events).toEqual(['swipeEnd', 'swipeEnd'])
    expect(surface.active?.to).toBe(0)
    surface.finish()
    expect(controller.restingLeft).toBe(0)
  })

  test('is cancelled by a swipe that begins before it', async () => {
    const { controller, surface } = setUp()
    controller.startMountBounce()
    controller.begin()
    controller.move(gesture(-100))
    controller.end(gesture(-100))
    surface.finish()
    await Bun.sleep(ON_MOUNT_BOUNCE_DELAY + 50)
    expect(surface.active).toBeUndefined()
    expect(controller.restingLeft).toBe(-240)
  })

  test('can be cancelled', async () => {
    const { controller, surface } = setUp()
    controller.startMountBounce()
    controller.cancelMountBounce()
    await Bun.sleep(ON_MOUNT_BOUNCE_DELAY + 50)
    expect(surface.active).toBeUndefined()
  })

  test('is cancelled by dispose()', async () => {
    const { controller, surface } = setUp()
    controller.startMountBounce()
    controller.dispose()
    await Bun.sleep(ON_MOUNT_BOUNCE_DELAY + 50)
    expect(surface.active).toBeUndefined()
  })
})
