import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useState,
  useSyncExternalStore,
  type ComponentType,
  type ReactNode,
} from 'react'
import {
  List,
  createListDataSource,
  type ListItem,
  type ListProps,
  type ListRenderers,
  type RefreshControl,
} from 'nitro-ui-renderer'
import { InternalSwipeableRow } from './SwipeableRow'

type RowTypes<ItemT> = { row: ItemT }

/** What {@linkcode SwipeableFlatListProps.renderItem} and its siblings receive. */
export interface SwipeableListRenderItemInfo<ItemT> {
  /** The item from `data`. */
  readonly item: ItemT
  /** The item's position in `data`. */
  readonly index: number
}

/** Props for an {@linkcode ItemSeparatorComponent}, as a FlatList passes them. */
export interface SwipeableListSeparatorProps<ItemT> {
  /** Always `false`: rows don't highlight their separators. */
  readonly highlighted: boolean
  /** The item above the separator. */
  readonly leadingItem: ItemT
}

/**
 * Props for a {@linkcode SwipeableFlatList}: the original list's own props, plus the
 * FlatList props this list supports and the native list's props.
 */
export interface SwipeableFlatListProps<ItemT>
  extends Omit<ListProps<RowTypes<ItemT>>, 'dataSource' | 'renderers' | 'horizontal' | 'refreshControl'> {
  /** The items to show. */
  data: readonly ItemT[] | null | undefined
  /** Renders an item's row. */
  renderItem: (info: SwipeableListRenderItemInfo<ItemT>) => ReactNode
  /**
   * Returns an item's unique, stable key. Defaults to the item's `key`, then its `id`,
   * then its index, as FlatList does.
   */
  keyExtractor?: (item: ItemT, index: number) => string
  /** Renders the quick actions revealed behind an item. Return nothing to make the row unswipeable. */
  renderQuickActions?: (info: SwipeableListRenderItemInfo<ItemT>) => ReactNode
  /** How far, in points, rows open: one distance, or one per item. */
  maxSwipeDistance?: number | ((info: SwipeableListRenderItemInfo<ItemT>) => number)
  /** Bounces the first swipeable row shortly after it mounts, to show that rows swipe. Defaults to `true`. */
  bounceFirstRowOnMount?: boolean
  /** Rendered between items, but not after the last one. */
  ItemSeparatorComponent?: ComponentType<SwipeableListSeparatorProps<ItemT>>
  /** Re-renders every row when it changes, for rows that depend on more than their item. */
  extraData?: unknown
  /** Enables pull to refresh. Called once when the user pulls far enough and releases. */
  onRefresh?: () => void
  /** Keeps the refresh indicator showing until the refresh finishes. Defaults to `false`. */
  refreshing?: boolean
  /** Moves the refresh indicator down, in points. */
  progressViewOffset?: number
  /** The native list's pull-to-refresh settings, used when `onRefresh` is not set. */
  refreshControl?: RefreshControl
}

const NONE_OPEN = 0
const OTHER_OPEN = 1
const THIS_OPEN = 2

/** The list state rows read: which row is open, and where each item is. */
class SwipeableListState {
  private openKey: string | null = null
  private indexByKey = new Map<string, number>()
  private count = 0
  private readonly listeners = new Set<() => void>()
  /** The key of the row that bounces on mount, once chosen; `null` once it has bounced or if none should. */
  public bounceKey: string | null | undefined

  public constructor(bounceFirstRowOnMount: boolean) {
    this.bounceKey = bounceFirstRowOnMount ? undefined : null
  }

  public readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  public readonly closeOpenRow = (): void => {
    this.setOpenKey(null)
  }

  public openState(key: string): number {
    if (this.openKey === null) {
      return NONE_OPEN
    }
    return this.openKey === key ? THIS_OPEN : OTHER_OPEN
  }

  public indexOf(key: string): number {
    return this.indexByKey.get(key) ?? -1
  }

  public isLast(key: string): boolean {
    return this.indexOf(key) === this.count - 1
  }

  public setOpenKey(key: string | null): void {
    if (this.openKey === key) {
      return
    }
    this.openKey = key
    this.notify()
  }

  public setKeys(keys: readonly string[]): void {
    const indexByKey = new Map<string, number>()
    for (const [index, key] of keys.entries()) {
      indexByKey.set(key, index)
    }
    this.indexByKey = indexByKey
    this.count = keys.length
    this.notify()
  }

  private notify(): void {
    for (const listener of [...this.listeners]) {
      listener()
    }
  }
}

function defaultKeyExtractor(item: unknown, index: number): string {
  if (typeof item === 'object' && item !== null) {
    const { key, id } = item as { key?: unknown; id?: unknown }
    if (key != null) {
      return String(key)
    }
    if (id != null) {
      return String(id)
    }
  }
  return String(index)
}

const renderNoQuickActions = (): ReactNode => null

interface SwipeableCellProps<ItemT> {
  readonly itemKey: string
  readonly item: ItemT
  readonly state: SwipeableListState
  readonly renderItem: (info: SwipeableListRenderItemInfo<ItemT>) => ReactNode
  readonly renderQuickActions: (info: SwipeableListRenderItemInfo<ItemT>) => ReactNode
  readonly maxSwipeDistance: SwipeableFlatListProps<ItemT>['maxSwipeDistance']
  readonly Separator: ComponentType<SwipeableListSeparatorProps<ItemT>> | undefined
}

function SwipeableCell<ItemT>(props: SwipeableCellProps<ItemT>): ReactNode {
  const { itemKey, item, state, Separator } = props
  // Read through the state so recycled cells always see their item's current position.
  const index = useSyncExternalStore(state.subscribe, () => state.indexOf(itemKey))
  const isLast = useSyncExternalStore(state.subscribe, () => state.isLast(itemKey))
  const openState = useSyncExternalStore(state.subscribe, () => state.openState(itemKey))

  const info: SwipeableListRenderItemInfo<ItemT> = { item: item, index: index }
  const slideoutView = props.renderQuickActions(info)
  const swipeable = Boolean(slideoutView)
  // Like the original, only the first swipeable row the list renders bounces.
  if (swipeable && state.bounceKey === undefined) {
    state.bounceKey = itemKey
  }
  const shouldBounceOnMount = swipeable && state.bounceKey === itemKey
  useEffect(() => {
    if (shouldBounceOnMount) {
      state.bounceKey = null
    }
  }, [shouldBounceOnMount, state])

  const separator = Separator !== undefined && !isLast ? <Separator highlighted={false} leadingItem={item} /> : null
  if (!swipeable) {
    return (
      <>
        {props.renderItem(info)}
        {separator}
      </>
    )
  }
  const maxSwipeDistance = typeof props.maxSwipeDistance === 'function' ? props.maxSwipeDistance(info) : props.maxSwipeDistance
  return (
    <>
      <InternalSwipeableRow
        recycleKey={itemKey}
        slideoutView={slideoutView}
        isOpen={openState === THIS_OPEN}
        maxSwipeDistance={maxSwipeDistance}
        onOpen={() => state.setOpenKey(itemKey)}
        onClose={state.closeOpenRow}
        shouldBounceOnMount={shouldBounceOnMount}
        locksEnclosingScroll={true}
        onEnclosingScroll={openState === NONE_OPEN ? undefined : state.closeOpenRow}
      >
        {props.renderItem(info)}
      </InternalSwipeableRow>
      {separator}
    </>
  )
}

/**
 * A list of swipeable rows with quick actions, on the platform's native recycling list.
 *
 * - At most one row is open: opening a row closes the others, and scrolling closes it.
 * - The first swipeable row can bounce on mount to show that rows swipe.
 * - The list stops scrolling while a row is being swiped.
 *
 * Rows are recycled, so a row's component state carries over to the next item it shows.
 */
export function SwipeableFlatList<ItemT>(props: SwipeableFlatListProps<ItemT>): ReactNode {
  const {
    data,
    renderItem,
    keyExtractor = defaultKeyExtractor,
    renderQuickActions = renderNoQuickActions,
    maxSwipeDistance,
    bounceFirstRowOnMount = true,
    ItemSeparatorComponent,
    extraData,
    onRefresh,
    refreshing = false,
    progressViewOffset,
    refreshControl,
    ...listProps
  } = props

  const [state] = useState(() => new SwipeableListState(bounceFirstRowOnMount))
  const [dataSource] = useState(() =>
    createListDataSource<RowTypes<ItemT>>({
      isContentEqualByType: { row: (oldItem, newItem) => oldItem.data === newItem.data },
    }),
  )

  useLayoutEffect(() => {
    const items: ListItem<RowTypes<ItemT>>[] = []
    const keys: string[] = []
    for (const [index, item] of (data ?? []).entries()) {
      const key = keyExtractor(item, index)
      keys.push(key)
      items.push({ key: key, type: 'row', data: item })
    }
    state.setKeys(keys)
    dataSource.replaceData(items)
  }, [data, keyExtractor, dataSource, state])

  const renderers = useMemo<ListRenderers<RowTypes<ItemT>>>(
    () => ({
      row: ({ item }) => (
        <SwipeableCell
          itemKey={item.key}
          item={item.data}
          state={state}
          renderItem={renderItem}
          renderQuickActions={renderQuickActions}
          maxSwipeDistance={maxSwipeDistance}
          Separator={ItemSeparatorComponent}
        />
      ),
    }),
    // extraData has no use inside; changing it re-renders every row.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [state, renderItem, renderQuickActions, maxSwipeDistance, ItemSeparatorComponent, extraData],
  )

  const resolvedRefreshControl: RefreshControl | undefined =
    onRefresh === undefined
      ? refreshControl
      : { onRefresh: onRefresh, refreshing: refreshing, progressViewOffset: progressViewOffset }

  return <List {...listProps} dataSource={dataSource} renderers={renderers} refreshControl={resolvedRefreshControl} />
}
