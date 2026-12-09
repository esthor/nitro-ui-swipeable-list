import {
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
  type Ref,
} from 'react'
import { View, type ViewRef } from 'nitro-ui-renderer'
import { SwipeController, type SwipeOptions, type SwipeSurface } from './SwipeController'
import { SwipeableRowHostView } from './SwipeableRowHostView'
import type { SwipeableRowHost } from './specs/SwipeableRowHost.nitro'

/** Props for a {@linkcode SwipeableRow}, the same as the original row's. */
export interface SwipeableRowProps {
  /** The row's content, which slides to reveal the slideout view. */
  children?: ReactNode
  /** Closes the row when it changes from `true` to `false`, without calling `onClose`. */
  isOpen?: boolean
  /** How far, in points, the row opens. Defaults to 0. */
  maxSwipeDistance?: number
  /** Called when a swipe or {@linkcode SwipeableRowHandle.close} closes the row. */
  onClose?: () => void
  /** Called when a swipe opens the row, and when a right swipe from closed bounces it. */
  onOpen?: () => void
  /** Called when the finger lifts after a swipe. */
  onSwipeEnd?: () => void
  /** Called on every move of a swipe. */
  onSwipeStart?: () => void
  /** Ignores swipes to the right while the row is closed. Defaults to `false`. */
  preventSwipeRight?: boolean
  /** Bounces the row shortly after it mounts, to show that it can be swiped. */
  shouldBounceOnMount?: boolean
  /** The view revealed behind the row, such as its quick actions. */
  slideoutView?: ReactNode
  /** How far, in points, a released swipe must travel to finish opening or closing. Defaults to 30. */
  swipeThreshold?: number
  /** Receives a {@linkcode SwipeableRowHandle}. */
  ref?: Ref<SwipeableRowHandle>
}

/** Controls a {@linkcode SwipeableRow} through its `ref`. */
export interface SwipeableRowHandle {
  /** Closes the row and calls `onClose`. */
  close(): void
}

/** @internal Props a {@linkcode SwipeableFlatList} sets on its rows. */
export interface InternalSwipeableRowProps {
  /** Identifies the item a recycled row shows. A new key resets the row as if it had just mounted. */
  recycleKey?: string
  /** Stops the enclosing list scrolling during a swipe, as the original list does. */
  locksEnclosingScroll?: boolean
  /** Called whenever the enclosing list scrolls, while set. */
  onEnclosingScroll?: () => void
}

type Props = SwipeableRowProps & InternalSwipeableRowProps

const SLIDEOUT_LAYOUT = { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0 } as const

function SwipeableRowImplementation(props: Props): ReactNode {
  const propsRef = useRef(props)
  const hostRef = useRef<SwipeableRowHost>(null)
  const foregroundRef = useRef<ViewRef>(null)
  const isRTLRef = useRef(false)
  const wasOpenRef = useRef(props.isOpen ?? false)
  const recycleKeyRef = useRef(props.recycleKey)

  const [controller] = useState(() => {
    const surface: SwipeSurface = {
      setLeft: (left) => {
        hostRef.current?.setForegroundLeft(left)
      },
      animate: (to, frames, onEnd) => {
        hostRef.current?.animateForeground(to, frames, onEnd)
      },
      stopAnimation: () => {
        hostRef.current?.stopForegroundAnimation()
      },
    }
    const getOptions = (): SwipeOptions => {
      const current = propsRef.current
      return {
        isRTL: isRTLRef.current,
        maxSwipeDistance: current.maxSwipeDistance,
        preventSwipeRight: current.preventSwipeRight,
        swipeThreshold: current.swipeThreshold,
        onOpen: current.onOpen,
        onClose: current.onClose,
        onSwipeStart: () => {
          if (current.locksEnclosingScroll === true) {
            hostRef.current?.setEnclosingScrollEnabled(false)
          }
          current.onSwipeStart?.()
        },
        onSwipeEnd: () => {
          if (current.locksEnclosingScroll === true) {
            hostRef.current?.setEnclosingScrollEnabled(true)
          }
          current.onSwipeEnd?.()
        },
      }
    }
    return new SwipeController(surface, getOptions)
  })

  useLayoutEffect(() => {
    propsRef.current = props
  })

  useLayoutEffect(() => {
    const host = hostRef.current
    if (host === null) {
      return
    }
    isRTLRef.current = host.isRTL
    host.setForeground(foregroundRef.current ?? undefined)
    attachSwipeHandlers(host, controller)
    return () => {
      controller.dispose()
      host.clearSwipeHandlers()
      host.setForeground(undefined)
    }
  }, [controller])

  // A recycled row shows a new item: start over, as the original does with a new row.
  // This runs before the isOpen check so the previous item's state can't close the new one.
  useLayoutEffect(() => {
    if (recycleKeyRef.current === props.recycleKey) {
      return
    }
    recycleKeyRef.current = props.recycleKey
    wasOpenRef.current = propsRef.current.isOpen ?? false
    controller.reset()
    // Clearing the handlers disables the row's recognizer, which drops the touch it was
    // following, whether or not a swipe had begun, so the new item can't take a touch that
    // went down on the previous one. It also unlocks the list, which the dropped swipe won't
    // reach onSwipeEnd to do. The host only unlocks a list it locked itself.
    const host = hostRef.current
    if (host !== null) {
      host.clearSwipeHandlers()
      attachSwipeHandlers(host, controller)
    }
  }, [controller, props.recycleKey])

  const isOpen = props.isOpen ?? false
  useLayoutEffect(() => {
    if (wasOpenRef.current && !isOpen) {
      controller.closeQuietly()
    }
    wasOpenRef.current = isOpen
  }, [controller, isOpen])

  useEffect(() => {
    if (propsRef.current.shouldBounceOnMount === true) {
      controller.startMountBounce()
    }
    return () => {
      controller.cancelMountBounce()
    }
  }, [controller, props.recycleKey])

  const watchesEnclosingScroll = props.onEnclosingScroll !== undefined
  useLayoutEffect(() => {
    const host = hostRef.current
    if (host === null || !watchesEnclosingScroll) {
      return
    }
    host.setOnEnclosingScroll(() => {
      propsRef.current.onEnclosingScroll?.()
    })
    return () => {
      host.setOnEnclosingScroll(undefined)
    }
  }, [watchesEnclosingScroll])

  useImperativeHandle(props.ref, () => ({ close: () => controller.close() }), [controller])

  return (
    <SwipeableRowHostView ref={hostRef}>
      <View layout={SLIDEOUT_LAYOUT}>{props.slideoutView}</View>
      <View ref={foregroundRef}>{props.children}</View>
    </SwipeableRowHostView>
  )
}

/** Sends the host's swipes to the controller. */
function attachSwipeHandlers(host: SwipeableRowHost, controller: SwipeController): void {
  host.setSwipeHandlers(
    (dx, dy) => controller.shouldCapture({ dx: dx, dy: dy, vx: 0 }),
    (phase, dx, dy, vx) => {
      switch (phase) {
        case 'began':
          // The original row ignores the move that starts the swipe.
          controller.begin()
          return
        case 'changed':
          controller.move({ dx: dx, dy: dy, vx: vx })
          return
        case 'ended':
        case 'cancelled':
          controller.end({ dx: dx, dy: dy, vx: vx })
          return
      }
    },
  )
}

/** @internal The row with the props its list sets. */
export const InternalSwipeableRow: (props: Props) => ReactNode = SwipeableRowImplementation

/**
 * A row that swipes to reveal a view behind it, such as quick actions. Swipe left to
 * open it; a short swipe right from closed bounces it back.
 */
export const SwipeableRow: (props: SwipeableRowProps) => ReactNode = SwipeableRowImplementation
