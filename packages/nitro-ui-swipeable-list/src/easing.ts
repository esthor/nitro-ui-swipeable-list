/** Maps an animation's linear progress, from 0 to 1, to its eased progress. */
export type Easing = (t: number) => number

/** The time between animation frames at 60 frames per second, in milliseconds. */
export const FRAME_DURATION = 1000 / 60

const NEWTON_ITERATIONS = 8
const PRECISION = 1e-7
const MIN_SLOPE = 1e-6

/**
 * A cubic Bézier timing curve from (0, 0) to (1, 1) with control points (x1, y1) and
 * (x2, y2), like CSS's `cubic-bezier()`.
 * @throws If x1 or x2 is outside 0 to 1, where the curve is not a function of time.
 */
export function cubicBezier(x1: number, y1: number, x2: number, y2: number): Easing {
  if (!(x1 >= 0 && x1 <= 1 && x2 >= 0 && x2 <= 1)) {
    throw new RangeError('cubicBezier needs x1 and x2 between 0 and 1.')
  }
  // Each coordinate is the polynomial ((a s + b) s + c) s of the curve parameter s.
  const cx = 3 * x1
  const bx = 3 * (x2 - x1) - cx
  const ax = 1 - cx - bx
  const cy = 3 * y1
  const by = 3 * (y2 - y1) - cy
  const ay = 1 - cy - by
  const sampleX = (s: number) => ((ax * s + bx) * s + cx) * s
  const sampleY = (s: number) => ((ay * s + by) * s + cy) * s
  const slopeX = (s: number) => (3 * ax * s + 2 * bx) * s + cx

  // Finds the parameter s where the curve reaches time x: Newton's method first,
  // then bisection wherever the curve is too flat for Newton to converge.
  function parameterAt(x: number): number {
    let s = x
    for (let iteration = 0; iteration < NEWTON_ITERATIONS; iteration++) {
      const error = sampleX(s) - x
      if (Math.abs(error) < PRECISION) {
        return s
      }
      const slope = slopeX(s)
      if (Math.abs(slope) < MIN_SLOPE) {
        break
      }
      s = Math.min(1, Math.max(0, s - error / slope))
    }
    let low = 0
    let high = 1
    s = x
    while (high - low > PRECISION) {
      const value = sampleX(s)
      if (Math.abs(value - x) < PRECISION) {
        return s
      }
      if (value < x) {
        low = s
      } else {
        high = s
      }
      s = (low + high) / 2
    }
    return s
  }

  return (t) => {
    if (t <= 0) {
      return 0
    }
    if (t >= 1) {
      return 1
    }
    return sampleY(parameterAt(t))
  }
}

/** Speeds up from rest: the curve React Native calls `Easing.ease`. */
export const ease: Easing = cubicBezier(0.42, 0, 1, 1)

/** Runs `easing` forwards over the first half and backwards over the second, so it starts and ends at rest. */
export function inOut(easing: Easing): Easing {
  return (t) => (t < 0.5 ? easing(t * 2) / 2 : 1 - easing((1 - t) * 2) / 2)
}

/** The default curve of React Native's `Animated.timing`. */
export const easeInOut: Easing = inOut(ease)

/**
 * Samples `easing` once per frame at 60 frames per second over `duration` milliseconds,
 * the same way React Native's native animation driver does: `round(duration / 16.67)`
 * evenly spaced samples from 0, then the final value. Played back one frame apart, the
 * samples last as long as the duration, rounded to whole frames.
 */
export function sampleFrames(duration: number, easing: Easing = easeInOut): number[] {
  const count = Number.isFinite(duration) && duration > 0 ? Math.round(duration / FRAME_DURATION) : 0
  const frames: number[] = []
  for (let frame = 0; frame < count; frame++) {
    frames.push(easing(frame / count))
  }
  frames.push(easing(1))
  return frames
}
