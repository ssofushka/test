// Renders slides from a PDF exported by Microsoft PowerPoint (not LibreOffice).
// Run: swift scripts/pdf_to_png.swift path/to/lesson.pdf path/to/output
import Foundation
import PDFKit
import AppKit

guard CommandLine.arguments.count == 3 else {
    fputs("Usage: swift pdf_to_png.swift file.pdf output_directory\n", stderr)
    exit(2)
}
let input = URL(fileURLWithPath: CommandLine.arguments[1])
let output = URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true)
guard let document = PDFDocument(url: input), document.pageCount > 0 else {
    fputs("Cannot open PowerPoint PDF: \(input.path)\n", stderr)
    exit(3)
}
try FileManager.default.createDirectory(at: output, withIntermediateDirectories: true)
for i in 0..<document.pageCount {
    guard let page = document.page(at: i) else { exit(4) }
    let rect = page.bounds(for: .mediaBox)
    guard rect.width > 0 && rect.height > 0 else { exit(5) }
    let size = NSSize(width: 1920, height: 1920 * rect.height / rect.width)
    let preview = page.thumbnail(of: size, for: .mediaBox)
    guard let tiff = preview.tiffRepresentation,
          let bitmap = NSBitmapImageRep(data: tiff),
          let png = bitmap.representation(using: .png, properties: [:]) else {
        fputs("PNG conversion failed for page \(i+1)\n", stderr)
        exit(6)
    }
    let target = output.appendingPathComponent(String(format: "%03d.png", i+1))
    try png.write(to: target, options: .atomic)
}
print("Exported \(document.pageCount) slides from PowerPoint PDF")
