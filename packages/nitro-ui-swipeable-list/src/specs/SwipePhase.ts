/**
 * A stage of a horizontal swipe.
 *
 * - `'began'`: the first move after the swipe was accepted.
 * - `'changed'`: every move after that.
 * - `'ended'`: the finger lifted.
 * - `'cancelled'`: the system took the touch away.
 */
export type SwipePhase = 'began' | 'changed' | 'ended' | 'cancelled'
