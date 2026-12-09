# nitro-ui-swipeable-list

A swipeable list for [NitroUI](https://github.com/margelo/nitro-ui), the framework from Marc Rousavy ([@mrousavy](https://x.com/mrousavy)) and Mike Grabowski ([@grabbou](https://x.com/grabbou)), with quick actions, gestures and animations. It's a 1:1 port of [react-native-swipeable-list](https://github.com/esthor/react-native-swipeable-list): the same props, the same behaviour and the same quick actions, built on the framework's native list, gesture recognizers and animations.

[`bench/RESULTS.md`](bench/RESULTS.md) measures the port on NitroUI 0.3.0 against the original, with the same inbox example and the same scripted touches on one Mac's iOS simulator. While swiping, a run has 2 hitches against the original's 22, and the app holds 31 MB against 110 MB. [`bench/`](bench/README.md) is the benchmark that measured them.

The library isn't published to npm yet.

## License

[MIT](LICENSE)
