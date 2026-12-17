import AppKit
func color(_ n:Int)->NSColor { NSColor(srgbRed:CGFloat(n>>16)/255,green:CGFloat(n>>8&255)/255,blue:CGFloat(n&255)/255,alpha:1) }
func pt(_ x:CGFloat,_ y:CGFloat)->NSPoint {NSPoint(x:x,y:y)}
let img = NSImage(size: NSSize(width:1024,height:1024))
img.lockFocus()
let base=NSBezierPath(roundedRect:NSRect(x:100,y:100,width:824,height:824),xRadius:187,yRadius:187)
let sh=NSShadow(); sh.shadowColor = NSColor.black.withAlphaComponent(0.28);sh.shadowOffset=NSSize(width:0,height:-12);sh.shadowBlurRadius=20
NSGraphicsContext.saveGraphicsState();sh.set();color(0x2340ae).setFill();base.fill();NSGraphicsContext.restoreGraphicsState()
base.addClip()
NSGradient(colors:[color(0x21e6ec),color(0x167bff),color(0x4633d4),color(0x982de6)])!.draw(in:base,angle:-52)
NSGradient(starting:color(0xfda7ff),ending:color(0xea62ff).withAlphaComponent(0))!.draw(fromCenter:pt(895,138),radius:0,toCenter:pt(895,138),radius:490,options:[])
NSColor.white.withAlphaComponent(0.32).setStroke();base.lineWidth=9;base.stroke()
let ring=NSBezierPath(ovalIn:NSRect(x:261,y:335,width:440,height:440))
let h=NSBezierPath(); h.move(to:pt(642,394));h.line(to:pt(763,273));h.lineCapStyle = .round;h.lineWidth=94
NSGraphicsContext.saveGraphicsState();sh.shadowColor=color(0x131873).withAlphaComponent(0.5);sh.set()
NSColor.white.setStroke();h.stroke();ring.lineWidth=66;ring.stroke();NSGraphicsContext.restoreGraphicsState()
NSGradient(starting:color(0xb1fbff),ending:color(0x6f57ff))!.draw(in:NSBezierPath(ovalIn:NSRect(x:294,y:368,width:374,height:374)),angle:-65)
let star=NSBezierPath();star.move(to:pt(481,700))
star.curve(to:pt(626,555),controlPoint1:pt(500,610),controlPoint2:pt(536,574))
star.curve(to:pt(481,410),controlPoint1:pt(536,536),controlPoint2:pt(500,500))
star.curve(to:pt(336,555),controlPoint1:pt(462,500),controlPoint2:pt(426,536))
star.curve(to:pt(481,700),controlPoint1:pt(426,574),controlPoint2:pt(462,610))
NSColor.white.setFill();star.fill();star.lineJoinStyle = .round;star.lineWidth=10;star.stroke()
img.unlockFocus()
let src=NSBitmapImageRep(data:img.tiffRepresentation!)!
for n in [16,32,128,256,512] { for scale in [1,2] {
let k=n*scale
let rep=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:k,pixelsHigh:k,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
let ctx=NSGraphicsContext(bitmapImageRep:rep)!;NSGraphicsContext.current=ctx;ctx.imageInterpolation = .high
src.draw(in:NSRect(x:0,y:0,width:k,height:k))
try! rep.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:"Region.iconset/icon_\(n)x\(n)\(scale==2 ? "@2x" : "").png"))
}}
