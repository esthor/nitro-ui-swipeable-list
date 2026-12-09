internal import Foundation
internal import NitroModules
internal import QuartzCore
internal import NitroUIRenderer
internal import UIKit

/// Casts a shadow from what its children draw. With no shadow path, Core Animation shapes a
/// layer's shadow from the alpha of its content and sublayers, so a label inside gets a
/// shadow that follows its glyphs.
final class HybridTextShadowHost: HybridTextShadowHostSpec {
  typealias AllowedChildrenType = any View

  let view = TextShadowView()
  let layoutNode = LayoutNode()
  var parentReference: (any HybridViewSpec)?
  var gestureRecognizers: [any HybridGestureRecognizerSpec] = []

  override init() throws {
    try super.init()
  }

  func setShadow(color: Double, offsetX: Double, offsetY: Double, radius: Double) throws {
    guard offsetX.isFinite, offsetY.isFinite, radius.isFinite, radius >= 0 else {
      throw RuntimeError("Invalid text shadow: offset (\(offsetX), \(offsetY)), radius \(radius).")
    }
    guard color.isFinite, color >= 0, color <= Double(UInt32.max), color == color.rounded() else {
      throw RuntimeError("Invalid text shadow color \(color): expected a 0xRRGGBBAA number.")
    }
    let rgba = UInt32(color)
    let channel = { (shift: UInt32) in CGFloat((rgba >> shift) & 0xFF) / 255 }
    let layer = view.layer
    layer.shadowColor = CGColor(srgbRed: channel(24), green: channel(16), blue: channel(8), alpha: 1)
    layer.shadowOpacity = Float(channel(0))
    layer.shadowOffset = CGSize(width: offsetX, height: offsetY)
    // A text shadow's radius is a blur radius, about twice Core Animation's shadow radius.
    layer.shadowRadius = CGFloat(radius / 2)
  }
}

/// The host's view. It's rasterized, so the shadow is drawn once and reused while the text
/// stays the same, rather than worked out again from the text's shape on every frame.
final class TextShadowView: UIView {
  override init(frame: CGRect) {
    super.init(frame: frame)
    clipsToBounds = false
    layer.shouldRasterize = true
  }

  @available(*, unavailable)
  required init?(coder: NSCoder) {
    fatalError("init(coder:) is not supported")
  }

  override func didMoveToWindow() {
    super.didMoveToWindow()
    if window != nil {
      layer.rasterizationScale = traitCollection.displayScale
    }
  }
}
