# nitro-ui-swipeable-list

A swipeable list for [NitroUI](https://github.com/margelo/nitro-ui), with quick actions, gestures, and animations. It's a 1:1 port of [react-native-swipeable-list](https://github.com/esthor/react-native-swipeable-list): the same props, the same behaviour, and the same quick actions, built on the framework's native list, gesture recognizers, and animations. Swipes are tracked and animated natively.

On one Mac's iOS simulator, with the same inbox example and the same scripted touches, a run of swipes has 2 hitches against the original's 22, and the app holds 31 MB against 110 MB. [The results](https://github.com/esthor/nitro-ui-swipeable-list/blob/main/bench/RESULTS.md) have every measure and how it was taken.

## Install

```sh
npm i nitro-ui-swipeable-list
```

Version 0.1.0 runs on iOS, with NitroUI 0.3.0 (`nitro-ui-renderer` 0.3.0) and React 19.3.0. The app's `nitro-ui prepare` links its native module.

## Usage

```tsx
import SwipeableFlatList from 'nitro-ui-swipeable-list'

export function Inbox({ messages }: { messages: Message[] }) {
  return (
    <SwipeableFlatList
      layout={{ flex: 1 }}
      data={messages}
      keyExtractor={(message) => message.id}
      renderItem={({ item }) => <MessageRow message={item} />}
      renderQuickActions={({ item }) => <MessageActions message={item} />}
      maxSwipeDistance={240}
    />
  )
}
```

## SwipeableFlatList

| Prop | Type | Description |
| --- | --- | --- |
| `data` | `readonly ItemT[] \| null \| undefined` | The items to show. |
| `renderItem` | `({ item, index }) => ReactNode` | Renders an item's row. |
| `keyExtractor` | `(item, index) => string` | Returns an item's unique, stable key. Defaults to the item's `key`, then its `id`, then its index, as FlatList does. |
| `renderQuickActions` | `({ item, index }) => ReactNode` | Renders the quick actions revealed behind an item. Return nothing to make the row unswipeable. |
| `maxSwipeDistance` | `number \| ({ item, index }) => number` | How far, in points, rows open: one distance, or one per item. |
| `bounceFirstRowOnMount` | `boolean` | Bounces the first swipeable row shortly after it mounts, to show that rows swipe. Defaults to `true`. |
| `ItemSeparatorComponent` | `ComponentType<{ highlighted, leadingItem }>` | Rendered between items, but not after the last one. |
| `extraData` | `unknown` | Re-renders every row when it changes, for rows that depend on more than their item. |
| `onRefresh` | `() => void` | Enables pull to refresh. Called once when the user pulls far enough and releases. |
| `refreshing` | `boolean` | Keeps the refresh indicator showing until the refresh finishes. Defaults to `false`. |
| `progressViewOffset` | `number` | Moves the refresh indicator down, in points. |
| `refreshControl` | `RefreshControl` | The native list's pull-to-refresh settings, used when `onRefresh` is not set. |

The list also takes the native list's own props, such as `layout`, `style`, and `contentPadding`.

## SwipeableRow

`SwipeableRow` is one swipeable row, for use outside a list. It takes `children`, `slideoutView`, `maxSwipeDistance`, `swipeThreshold`, `isOpen`, `preventSwipeRight`, `shouldBounceOnMount`, `onOpen`, `onClose`, `onSwipeStart`, and `onSwipeEnd`, and its `ref` receives a `SwipeableRowHandle` whose `close()` closes the row.

## License

[MIT](LICENSE)
