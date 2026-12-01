// Draws the app icon and writes it as a 1024×1024 PNG: a black tile with the app's own chart (the price line,
// the season line under it, a red dot where it was bought and a green dot where it was sold).
// Usage: swift app/mac/tools/make-icon.swift OUTPUT.png      (app/mac/tools/make-icon.sh makes AppIcon.icns from it)
import AppKit

guard CommandLine.arguments.count == 2 else {
    FileHandle.standardError.write("usage: make-icon.swift OUTPUT.png\n".data(using: .utf8)!)
    exit(2)
}

let size = 1024
guard let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size, bitsPerSample: 8,
                                 samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                 colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0),
      let context = NSGraphicsContext(bitmapImageRep: rep) else { exit(1) }
NSGraphicsContext.current = context
let g = context.cgContext

func colour(_ hex: UInt32, _ alpha: CGFloat = 1) -> CGColor {
    CGColor(red: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
            blue: CGFloat(hex & 0xFF) / 255, alpha: alpha)
}

// Points are given with y measured from the top, as on a screen.
func p(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x, y: CGFloat(size) - y) }

// The tile: the 824pt rounded square of a macOS icon, with the soft shadow the system's own icons carry.
let tile = CGRect(x: 100, y: 100, width: 824, height: 824)
let shape = CGPath(roundedRect: tile, cornerWidth: 185, cornerHeight: 185, transform: nil)
g.saveGState()
g.setShadow(offset: CGSize(width: 0, height: -10), blur: 24, color: colour(0x000000, 0.35))
g.addPath(shape)
g.setFillColor(colour(0x0C0C0C))
g.fillPath()
g.restoreGState()
g.addPath(shape)
g.setStrokeColor(colour(0xFFFFFF, 0.10))
g.setLineWidth(2)
g.strokePath()

g.setLineCap(.round)
g.setLineJoin(.round)

// The season line.
g.setStrokeColor(colour(0x8C8C8C))
g.setLineWidth(26)
g.move(to: p(216, 716))
g.addCurve(to: p(776, 528), control1: p(414, 728), control2: p(624, 668))
g.strokePath()

// The price line.
let price = [p(216, 632), p(336, 552), p(436, 616), p(556, 432), p(648, 498), p(776, 322)]
g.setStrokeColor(colour(0xEDEDED))
g.setLineWidth(40)
g.addLines(between: price)
g.strokePath()

// Bought at the dip, sold at the high: a dot in the app's colours, ringed in the tile's colour.
func dot(_ at: CGPoint, _ hex: UInt32) {
    let r: CGFloat = 46
    g.setFillColor(colour(0x0C0C0C))
    g.fillEllipse(in: CGRect(x: at.x - r - 14, y: at.y - r - 14, width: (r + 14) * 2, height: (r + 14) * 2))
    g.setFillColor(colour(hex))
    g.fillEllipse(in: CGRect(x: at.x - r, y: at.y - r, width: r * 2, height: r * 2))
}
dot(price[2], 0xFF453A)
dot(price[5], 0x32D74B)

g.flush()
guard let png = rep.representation(using: .png, properties: [:]) else { exit(1) }
do {
    try png.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
} catch {
    exit(1)
}
