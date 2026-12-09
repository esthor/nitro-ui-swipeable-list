import { sampleFrames } from './easing'

/** The foreground's offset when the row is closed. */
export const CLOSED_LEFT_POSITION = 0
/** How far, in points, a touch moves sideways before it counts as a swipe. */
export const HORIZONTAL_SWIPE_DISTANCE_THRESHOLD = 10
/** The speed, in points per millisecond, past which a released swipe always finishes. */
export const HORIZONTAL_FULL_SWIPE_SPEED_THRESHOLD = 0.3
/** Swiping right from closed moves the foreground at a quarter of the finger's speed. */
export const SLOW_SPEED_SWIPE_FACTOR = 4
/** The duration, in milliseconds, of opening and closing. */
export const SWIPE_DURATION = 300
/** How long after mounting the first row waits before its hint bounce, in milliseconds. */
export const ON_MOUNT_BOUNCE_DELAY = 700
/** The duration, in milliseconds, of the first leg of the hint bounce. */
export const ON_MOUNT_BOUNCE_DURATION = 400
/** How far left of closed, in points, the row bounces after a right swipe from closed. */
export const RIGHT_SWIPE_BOUNCE_BACK_DISTANCE = 30
/** The duration, in milliseconds, of each leg of the bounce after a right swipe from closed. */
export const RIGHT_SWIPE_BOUNCE_BACK_DURATION = 300
/**
 * The longest right swipe from closed that still moves the foreground, measured as the
 * finger's travel: the foreground itself moves a quarter as far.
 */
export const RIGHT_SWIPE_THRESHOLD = 30 * SLOW_SPEED_SWIPE_FACTOR
/** The default distance, in points, past which a released swipe finishes. */
export const DEFAULT_SWIPE_THRESHOLD = 30

/** A touch's travel since the swipe was accepted, and its latest speed. */
export interface SwipeGesture {
  /** Horizontal travel in points. */
  readonly dx: number
  /** Vertical travel in points. */
  readonly dy: number
  /** Horizontal speed of the latest move, in points per millisecond. */
  readonly vx: number
}

/** Moves the foreground. Implemented natively by the row's host view. */
export interface SwipeSurface {
  /** Moves the foreground at once, stopping any animation without its `onEnd`. */
  setLeft(left: number): void
  /** Animates the foreground to `to` through `frames`; `onEnd` runs only if the animation finishes. */
  animate(to: number, frames: number[], onEnd: () => void): void
  /** Stops any animation where it is, without its `onEnd`. */
  stopAnimation(): void
}

/** The row's current props, read whenever the controller needs them. */
export interface SwipeOptions {
  readonly isRTL: boolean
  readonly maxSwipeDistance?: number
  readonly preventSwipeRight?: boolean
  readonly swipeThreshold?: number
  readonly onOpen?: () => void
  readonly onClose?: () => void
  readonly onSwipeStart?: () => void
  readonly onSwipeEnd?: () => void
}

interface PendingAnimation {
  readonly to: number
  /** Where the foreground comes to rest once this animation, and any it chains, has run. */
  readonly settlesAt: number
  readonly callback: (() => void) | undefined
}

/** Each interrupt can start one chained animation, and chains are at most two legs long. */
const MAX_INTERRUPTS = 8

/**
 * Decides where a swipeable row's foreground goes, the same way the original row does.
 *
 * The original stops an animation by starting another or by setting the value, and
 * either way runs the stopped animation's completion at once: the row records the
 * animation's target as its position, then runs any chained step. This controller does
 * the same before every move and animation, so a touch that lands mid-bounce ends in
 * the same state as the original.
 *
 * Three things differ, each fixing a way the original can end up showing a state it
 * didn't report. A release too short or slow to finish a swipe returns the row to where
 * it comes to rest: the original goes by where the row stood when its current animation
 * started, so the same release could open a row while its bounce settled closed, or close
 * one that was opening. A swipe cancels the hint bounce that hasn't started yet, which would otherwise
 * close a row the swipe opened. And after {@linkcode SwipeController.reset}, the rest of a
 * swipe already under way is ignored, so a recycled row doesn't follow a touch that began
 * on the item it showed before.
 */
export class SwipeController {
  private readonly surface: SwipeSurface
  private readonly getOptions: () => SwipeOptions
  private previousLeft = CLOSED_LEFT_POSITION
  private pending: PendingAnimation | undefined
  private bounceTimer: ReturnType<typeof setTimeout> | undefined
  private isSwiping = false
  private ignoresSwipe = false

  public constructor(surface: SwipeSurface, getOptions: () => SwipeOptions) {
    this.surface = surface
    this.getOptions = getOptions
  }

  /** Where the foreground comes to rest: where it is, or where its animations in flight end. */
  public get restingLeft(): number {
    return this.pending?.settlesAt ?? this.previousLeft
  }

  /** Whether a touch that has travelled this far should become a swipe. */
  public shouldCapture(gesture: SwipeGesture): boolean {
    return gesture.dy < 10 && this.isValidSwipe(gesture)
  }

  /** Starts a swipe once a touch has been captured. The move that captured it isn't followed. */
  public begin(): void {
    this.cancelMountBounce()
    this.isSwiping = true
    this.ignoresSwipe = false
  }

  /** Follows the finger. */
  public move(gesture: SwipeGesture): void {
    if (this.ignoresSwipe || this.isSwipingExcessivelyRightFromClosedPosition(gesture)) {
      return
    }
    this.getOptions().onSwipeStart?.()
    const left = this.isSwipingRightFromClosed(gesture)
      ? this.previousLeft + gesture.dx / SLOW_SPEED_SWIPE_FACTOR
      : this.previousLeft + gesture.dx
    this.interrupt()
    this.surface.setLeft(left)
  }

  /** Finishes a swipe when the finger lifts or the system takes the touch away. */
  public end(gesture: SwipeGesture): void {
    this.isSwiping = false
    if (this.ignoresSwipe) {
      this.ignoresSwipe = false
      return
    }
    const options = this.getOptions()
    const horizontalDistance = options.isRTL ? -gesture.dx : gesture.dx
    if (this.isSwipingRightFromClosed(gesture)) {
      options.onOpen?.()
      this.animateBounceBack(RIGHT_SWIPE_BOUNCE_BACK_DURATION)
    } else if (this.shouldAnimateRemainder(gesture)) {
      if (horizontalDistance < 0) {
        options.onOpen?.()
        this.animateToOpenPositionWith(gesture.vx, horizontalDistance)
      } else {
        options.onClose?.()
        this.animateToClosedPosition()
      }
    } else if (this.restingLeft === CLOSED_LEFT_POSITION) {
      this.animateToClosedPosition()
    } else {
      this.animateToOpenPosition()
    }
    options.onSwipeEnd?.()
  }

  /** Closes the row and reports it through `onClose`. */
  public close(): void {
    this.getOptions().onClose?.()
    this.animateToClosedPosition()
  }

  /** Closes the row without reporting it, as when its `isOpen` prop turns false. */
  public closeQuietly(): void {
    this.animateToClosedPosition()
  }

  /** Starts the delayed hint bounce that shows the row can be swiped. */
  public startMountBounce(): void {
    this.cancelMountBounce()
    this.bounceTimer = setTimeout(() => {
      this.bounceTimer = undefined
      this.animateBounceBack(ON_MOUNT_BOUNCE_DURATION)
    }, ON_MOUNT_BOUNCE_DELAY)
  }

  /** Cancels a hint bounce that hasn't started yet. */
  public cancelMountBounce(): void {
    if (this.bounceTimer !== undefined) {
      clearTimeout(this.bounceTimer)
      this.bounceTimer = undefined
    }
  }

  /**
   * Returns the row to closed at once, as if it had just mounted, without running any
   * callbacks. The rest of a swipe already under way is ignored.
   */
  public reset(): void {
    this.cancelMountBounce()
    this.ignoresSwipe = this.ignoresSwipe || this.isSwiping
    this.isSwiping = false
    this.pending = undefined
    this.previousLeft = CLOSED_LEFT_POSITION
    this.surface.setLeft(CLOSED_LEFT_POSITION)
  }

  /** Releases the row's timer. Animations already in flight finish without callbacks. */
  public dispose(): void {
    this.cancelMountBounce()
    this.pending = undefined
  }

  /** Stops the animation in flight and runs its completion, and any it chains, at once. */
  private interrupt(): void {
    for (let count = 0; count < MAX_INTERRUPTS && this.pending !== undefined; count++) {
      const stopped = this.pending
      this.pending = undefined
      this.surface.stopAnimation()
      this.previousLeft = stopped.to
      stopped.callback?.()
    }
  }

  private animateTo(to: number, duration = SWIPE_DURATION, callback?: () => void, settlesAt = to): void {
    this.interrupt()
    const animation: PendingAnimation = { to: to, settlesAt: settlesAt, callback: callback }
    this.pending = animation
    this.surface.animate(to, sampleFrames(duration), () => {
      if (this.pending !== animation) {
        return
      }
      this.pending = undefined
      this.previousLeft = to
      callback?.()
    })
  }

  private animateToOpenPosition(): void {
    const { isRTL, maxSwipeDistance = 0 } = this.getOptions()
    const directionAwareMaxSwipeDistance = isRTL ? -maxSwipeDistance : maxSwipeDistance
    this.animateTo(-directionAwareMaxSwipeDistance)
  }

  private animateToOpenPositionWith(speed: number, distMoved: number): void {
    const { isRTL, maxSwipeDistance = 0 } = this.getOptions()
    // Finish at the finger's speed, but never slower than the threshold.
    const finishingSpeed = speed > HORIZONTAL_FULL_SWIPE_SPEED_THRESHOLD ? speed : HORIZONTAL_FULL_SWIPE_SPEED_THRESHOLD
    const duration = Math.abs((maxSwipeDistance - Math.abs(distMoved)) / finishingSpeed)
    const directionAwareMaxSwipeDistance = isRTL ? -maxSwipeDistance : maxSwipeDistance
    this.animateTo(-directionAwareMaxSwipeDistance, duration)
  }

  private animateToClosedPosition(duration = SWIPE_DURATION): void {
    this.animateTo(CLOSED_LEFT_POSITION, duration)
  }

  private animateBounceBack(duration: number): void {
    const { isRTL } = this.getOptions()
    const swipeBounceBackDistance = isRTL ? -RIGHT_SWIPE_BOUNCE_BACK_DISTANCE : RIGHT_SWIPE_BOUNCE_BACK_DISTANCE
    this.animateTo(
      -swipeBounceBackDistance,
      duration,
      () => {
        this.animateToClosedPosition(RIGHT_SWIPE_BOUNCE_BACK_DURATION)
      },
      CLOSED_LEFT_POSITION,
    )
  }

  private isSwipingRightFromClosed(gesture: SwipeGesture): boolean {
    const dx = this.getOptions().isRTL ? -gesture.dx : gesture.dx
    return this.previousLeft === CLOSED_LEFT_POSITION && dx > 0
  }

  // A little right swipe hints that the row can be swiped; right swipes do nothing else.
  private isSwipingExcessivelyRightFromClosedPosition(gesture: SwipeGesture): boolean {
    const dx = this.getOptions().isRTL ? -gesture.dx : gesture.dx
    return this.isSwipingRightFromClosed(gesture) && dx > RIGHT_SWIPE_THRESHOLD
  }

  // Ignores the finger drifting slightly during a tap.
  private isValidSwipe(gesture: SwipeGesture): boolean {
    const { preventSwipeRight = false } = this.getOptions()
    if (preventSwipeRight && this.previousLeft === CLOSED_LEFT_POSITION && gesture.dx > 0) {
      return false
    }
    return Math.abs(gesture.dx) > HORIZONTAL_SWIPE_DISTANCE_THRESHOLD
  }

  // Finishes the swipe once the finger has travelled far or fast enough.
  private shouldAnimateRemainder(gesture: SwipeGesture): boolean {
    const { swipeThreshold = DEFAULT_SWIPE_THRESHOLD } = this.getOptions()
    return Math.abs(gesture.dx) > swipeThreshold || gesture.vx > HORIZONTAL_FULL_SWIPE_SPEED_THRESHOLD
  }
}
