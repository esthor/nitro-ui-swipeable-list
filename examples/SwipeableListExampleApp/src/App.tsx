import { useState, type ReactNode } from 'react'
import { Text, View, useSafeAreaInsets } from 'nitro-ui-renderer'
import SwipeableFlatList from '@esthor/nitro-ui-swipeable-list'
import { TextShadow, type TextShadowStyle } from 'app-textshadow'
import { AlertDialog, usePress, type AlertContent } from './AlertDialog'
import { dummyData, type DummyDataItem } from './data/dummyData'

// A port of the original library's example app: the same inbox, rows, quick actions and alerts.

const darkColors = {
  background: '#121212',
  primary: '#BB86FC',
  primary2: '#3700b3',
  secondary: '#03DAC6',
  onBackground: '#FFFFFF',
  error: '#CF6679',
}

const colorEmphasis = {
  high: 0.87,
  medium: 0.6,
  disabled: 0.38,
}

/** One pixel on the 3x displays the example is measured on, as `StyleSheet.hairlineWidth` is there. */
const HAIRLINE = 1 / 3

/** The subject's glow, as the original's `textShadowColor`, `textShadowOffset` and `textShadowRadius` give it. */
const subjectShadow: TextShadowStyle = { color: darkColors.secondary, offsetX: 1, offsetY: 1, radius: 4 }

type Item = DummyDataItem

const extractItemKey = (item: Item): string => {
  return item.id.toString()
}

function RenderItem({ item }: { item: Item }): ReactNode {
  return (
    <View layout={{ height: 80, flexDirection: 'row', padding: 10 }} style={{ background: darkColors.background }}>
      <View
        layout={{ width: 40, height: 40, borderWidth: 1, marginRight: 7, alignSelf: 'center' }}
        style={{
          background: darkColors.onBackground,
          opacity: colorEmphasis.high,
          borderColor: darkColors.primary,
          cornerRadius: 20,
          boxShadow: [{ offsetX: 1, offsetY: 1, blurRadius: 4, color: 'rgba(3, 218, 198, 0.87)' }],
        }}
      />
      <View layout={{ maxWidth: 300 }} style={{ background: darkColors.background }}>
        <Text
          fontSize={16}
          color={darkColors.primary}
          style={{ opacity: colorEmphasis.high }}
          fontWeight="bold"
          numberOfLines={1}
        >
          {item.name}
        </Text>
        <TextShadow shadow={subjectShadow} style={{ opacity: colorEmphasis.high }}>
          <Text fontSize={14} color={darkColors.onBackground} fontWeight="bold" numberOfLines={1}>
            {`Subject: ${item.subject}`}
          </Text>
        </TextShadow>
        <Text
          fontSize={10}
          color={darkColors.onBackground}
          style={{ opacity: colorEmphasis.medium }}
          numberOfLines={2}
        >
          {item.text}
        </Text>
      </View>
    </View>
  )
}

function QuickActionButton(props: { label: string; background: string; onPress: () => void }): ReactNode {
  // Like the original's Pressable, only the label takes the tap.
  const press = usePress(props.onPress)
  return (
    <View layout={{ width: 80, alignItems: 'center', justifyContent: 'center' }} style={{ background: props.background }}>
      <Text
        fontWeight="bold"
        style={{ opacity: colorEmphasis.high }}
        color={darkColors.onBackground}
        fontSize={16}
        gestureRecognizers={press}
      >
        {props.label}
      </Text>
    </View>
  )
}

interface QuickActionsProps {
  index: number
  item: Item
  archiveItem: (itemId: Item['id']) => void
  snoozeItem: (itemId: Item['id']) => void
  deleteItem: (itemId: Item['id']) => void
}

const QuickActions = ({ item, archiveItem, snoozeItem, deleteItem }: QuickActionsProps): ReactNode => {
  return (
    <View layout={{ flex: 1, flexDirection: 'row', justifyContent: 'flex-end' }}>
      <QuickActionButton label="Archive" background={darkColors.primary} onPress={() => archiveItem(item.id)} />
      <QuickActionButton label="Snooze" background={darkColors.secondary} onPress={() => snoozeItem(item.id)} />
      <QuickActionButton label="Delete" background={darkColors.error} onPress={() => deleteItem(item.id)} />
    </View>
  )
}

function renderItemSeparator(): ReactNode {
  // Layout rounds frames to whole points, so a hairline-high view comes out zero high and
  // draws nothing. The slot keeps the original's height for layout. The line in it is laid
  // out a point high, over the row's last point, then scaled to a pixel and moved down onto
  // the row's last pixel, a pixel above where the original's line starts.
  return (
    <View layout={{ height: HAIRLINE }}>
      <View
        layout={{ position: 'absolute', left: 0, right: 0, bottom: 0, height: 1 }}
        style={{
          background: darkColors.onBackground,
          opacity: colorEmphasis.medium,
          scaleY: HAIRLINE,
          translateY: HAIRLINE,
        }}
      />
    </View>
  )
}

export function App(): ReactNode {
  const insets = useSafeAreaInsets()
  const [data, setData] = useState<readonly Item[]>(dummyData)
  const [alert, setAlert] = useState<AlertContent | null>(null)

  const deleteItem = (itemId: Item['id']) => {
    setData((current) => current.filter((item) => item.id !== itemId))
  }

  const alertThenDelete = (verb: string, itemId: Item['id']) => {
    setAlert({
      title: 'DISHONESTY ALERT',
      message: `Not gonna ${verb} it. We're actually are gonna just delete it.`,
      buttons: [
        { text: 'Just delete it?', onPress: () => deleteItem(itemId), style: 'destructive' },
        { text: 'Cancel', style: 'cancel' },
      ],
    })
  }

  const archiveItem = (itemId: Item['id']) => alertThenDelete('Archive', itemId)
  const snoozeItem = (itemId: Item['id']) => alertThenDelete('Snooze', itemId)

  return (
    <View layout={{ flex: 1, paddingTop: insets.top }} style={{ background: darkColors.background }}>
      <View layout={{ height: 80, justifyContent: 'center', alignItems: 'center', paddingTop: 10 }}>
        <Text fontSize={30} fontWeight="bold" color={darkColors.onBackground} style={{ opacity: colorEmphasis.high }}>
          Inbox
        </Text>
      </View>
      <SwipeableFlatList
        layout={{ flex: 1 }}
        style={{ background: darkColors.background }}
        contentPadding={{ bottom: insets.bottom }}
        keyExtractor={extractItemKey}
        data={data}
        renderItem={({ item }) => <RenderItem item={item} />}
        maxSwipeDistance={240}
        renderQuickActions={({ index, item }) => QuickActions({ index, item, archiveItem, snoozeItem, deleteItem })}
        bounceFirstRowOnMount={false}
        ItemSeparatorComponent={renderItemSeparator}
      />
      {alert === null ? null : <AlertDialog content={alert} onDismiss={() => setAlert(null)} />}
    </View>
  )
}
