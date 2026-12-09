import { useLayoutEffect, useMemo, useRef, type ReactNode } from 'react'
import { TapGestureRecognizer, Text, View, type ViewProps } from 'nitro-ui-renderer'

type GestureRecognizers = NonNullable<ViewProps['gestureRecognizers']>

/** A button in an {@linkcode AlertDialog}, as the original example's alert buttons are described. */
export interface AlertButton {
  readonly text: string
  readonly onPress?: () => void
  readonly style?: 'default' | 'cancel' | 'destructive'
}

/** What an {@linkcode AlertDialog} shows. */
export interface AlertContent {
  readonly title: string
  readonly message: string
  readonly buttons: readonly AlertButton[]
}

/** Returns a `gestureRecognizers` prop that calls the latest `onPress` on a tap. */
export function usePress(onPress: () => void): GestureRecognizers {
  const onPressRef = useRef(onPress)
  useLayoutEffect(() => {
    onPressRef.current = onPress
  })
  return useMemo(() => {
    const tap = new TapGestureRecognizer()
    tap.onTap = () => {
      onPressRef.current()
    }
    return [tap]
  }, [])
}

const ALERT_BLUE = '#0A84FF'
const ALERT_RED = '#FF453A'
const SEPARATOR = 'rgba(84, 84, 88, 0.65)'

function AlertDialogButton(props: { button: AlertButton; onDismiss: () => void; leadingSeparator: boolean }): ReactNode {
  const { button, onDismiss } = props
  const press = usePress(() => {
    onDismiss()
    button.onPress?.()
  })
  return (
    <View
      layout={{ flex: 1, height: 44, justifyContent: 'center', alignItems: 'center' }}
      gestureRecognizers={press}
    >
      {props.leadingSeparator ? (
        <View layout={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: 1 / 3 }} style={{ background: SEPARATOR }} />
      ) : null}
      <Text
        color={button.style === 'destructive' ? ALERT_RED : ALERT_BLUE}
        fontSize={17}
        fontWeight={button.style === 'cancel' ? 'semibold' : 'regular'}
      >
        {button.text}
      </Text>
    </View>
  )
}

/**
 * A stand-in for the platform alert the original example opens: the renderer has no
 * alert API yet, so this draws one over the app. As in a two-button system alert, the
 * cancel button sits on the left.
 */
export function AlertDialog(props: { content: AlertContent; onDismiss: () => void }): ReactNode {
  const { content, onDismiss } = props
  const buttons = [...content.buttons].sort((a, b) => Number(b.style === 'cancel') - Number(a.style === 'cancel'))
  return (
    <View
      layout={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, justifyContent: 'center', alignItems: 'center' }}
      style={{ background: 'rgba(0, 0, 0, 0.45)' }}
    >
      <View layout={{ width: 270, overflow: 'hidden' }} style={{ background: '#2C2C2E', cornerRadius: 14 }}>
        <View layout={{ paddingHorizontal: 16, paddingTop: 19, paddingBottom: 19, alignItems: 'center', gap: 4 }}>
          <Text color="#FFFFFF" fontSize={17} fontWeight="semibold" textAlign="center">
            {content.title}
          </Text>
          <Text color="#FFFFFF" fontSize={13} textAlign="center">
            {content.message}
          </Text>
        </View>
        <View layout={{ height: 1 / 3 }} style={{ background: SEPARATOR }} />
        <View layout={{ flexDirection: 'row' }}>
          {buttons.map((button, index) => (
            <AlertDialogButton key={button.text} button={button} onDismiss={onDismiss} leadingSeparator={index > 0} />
          ))}
        </View>
      </View>
    </View>
  )
}
