import { describe, expect, test } from 'bun:test'
import { FRAME_DURATION, cubicBezier, ease, easeInOut, inOut, sampleFrames } from './easing'

/** Solves the curve by dense bisection, independently of the implementation's solver. */
function referenceBezier(x1: number, y1: number, x2: number, y2: number, t: number): number {
  const at = (p1: number, p2: number, s: number) => 3 * (1 - s) ** 2 * s * p1 + 3 * (1 - s) * s ** 2 * p2 + s ** 3
  let low = 0
  let high = 1
  for (let iteration = 0; iteration < 200; iteration++) {
    const middle = (low + high) / 2
    if (at(x1, x2, middle) < t) {
      low = middle
    } else {
      high = middle
    }
  }
  return at(y1, y2, (low + high) / 2)
}

describe('cubicBezier', () => {
  test('starts at 0 and ends at 1', () => {
    const curve = cubicBezier(0.25, 0.1, 0.25, 1)
    expect(curve(0)).toBe(0)
    expect(curve(1)).toBe(1)
    expect(curve(-1)).toBe(0)
    expect(curve(2)).toBe(1)
  })

  test('matches a reference solver across the curve', () => {
    const curves: [number, number, number, number][] = [
      [0.42, 0, 1, 1],
      [0.25, 0.1, 0.25, 1],
      [0, 0, 0.58, 1],
      [0.42, 0, 0.58, 1],
      [0.68, -0.55, 0.27, 1.55],
      [1, 0, 0, 1],
    ]
    for (const [x1, y1, x2, y2] of curves) {
      const curve = cubicBezier(x1, y1, x2, y2)
      for (let step = 1; step < 100; step++) {
        const t = step / 100
        expect(curve(t)).toBeCloseTo(referenceBezier(x1, y1, x2, y2, t), 5)
      }
    }
  })

  test('is the identity for a straight curve', () => {
    const curve = cubicBezier(0, 0, 1, 1)
    for (let step = 0; step <= 20; step++) {
      expect(curve(step / 20)).toBeCloseTo(step / 20, 6)
    }
  })

  test('rejects control points that make time run backwards', () => {
    expect(() => cubicBezier(-0.1, 0, 1, 1)).toThrow(RangeError)
    expect(() => cubicBezier(0, 0, 1.1, 1)).toThrow(RangeError)
    expect(() => cubicBezier(Number.NaN, 0, 1, 1)).toThrow(RangeError)
  })
})

describe('easeInOut', () => {
  test('is ease run forwards then backwards', () => {
    expect(easeInOut(0)).toBe(0)
    expect(easeInOut(0.5)).toBeCloseTo(0.5, 9)
    expect(easeInOut(1)).toBe(1)
    expect(easeInOut(0.25)).toBeCloseTo(ease(0.5) / 2, 9)
  })

  test('is symmetric about the midpoint', () => {
    for (let step = 0; step <= 40; step++) {
      const t = step / 40
      expect(easeInOut(t) + easeInOut(1 - t)).toBeCloseTo(1, 9)
    }
  })

  test('inOut works with any curve', () => {
    const linear = inOut((t) => t)
    expect(linear(0.3)).toBeCloseTo(0.3, 9)
  })
})

describe('sampleFrames', () => {
  test('samples one frame per 1/60 s, then the end', () => {
    const frames = sampleFrames(300)
    expect(frames).toHaveLength(Math.round(300 / FRAME_DURATION) + 1)
    expect(frames).toHaveLength(19)
    expect(frames[0]).toBe(0)
    expect(frames.at(-1)).toBe(1)
    for (const [index, frame] of frames.entries()) {
      if (index < 18) {
        expect(frame).toBeCloseTo(easeInOut(index / 18), 12)
      }
      if (index > 0) {
        expect(frame).toBeGreaterThanOrEqual(frames[index - 1] ?? 0)
      }
    }
  })

  test('rounds the duration to whole frames', () => {
    expect(sampleFrames(400)).toHaveLength(25)
    expect(sampleFrames(8)).toHaveLength(1)
    expect(sampleFrames(9)).toHaveLength(2)
  })

  test('jumps to the end for durations with nothing to play', () => {
    expect(sampleFrames(0)).toEqual([1])
    expect(sampleFrames(-5)).toEqual([1])
    expect(sampleFrames(Number.NaN)).toEqual([1])
    expect(sampleFrames(Number.POSITIVE_INFINITY)).toEqual([1])
  })

  test('uses the given curve', () => {
    expect(sampleFrames(50, (t) => t)).toEqual([0, 1 / 3, 2 / 3, 1])
  })
})
