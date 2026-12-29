// Hears and reads a private cut with macOS alone. Nothing leaves this Mac and nothing is downloaded.
// Usage: senses hear <audio file>      One JSON array of timed words.
//        senses look < frame paths     One JSON object per frame with its lettering and faces.
//        senses look fast < paths      The same, with the plainer reader that doesn't need the Neural Engine.
// Exit 2 means the speech model is not installed. Boxes run from 0 to 1000, from the top left.
import AVFoundation
import Foundation
import Speech
import Vision

struct Word: Codable { let text: String; let start_ms: Int; let end_ms: Int; let confidence: Double }
struct Box: Codable { let x: Int; let y: Int; let w: Int; let h: Int }
struct Lettering: Codable { let text: String; let confidence: Double; let box: Box }
struct Frame: Codable { let text: [Lettering]; let faces: [Box] }

func send<T: Encodable>(_ value: T) throws {
    print(String(decoding: try JSONEncoder().encode(value), as: UTF8.self))
    fflush(stdout)
}

func hear(_ path: String) async throws {
    let locale = Locale(identifier: "en_US")
    guard SpeechTranscriber.isAvailable,
          await SpeechTranscriber.installedLocales.contains(where: { $0.identifier == locale.identifier })
    else { exit(2) }
    let transcriber = SpeechTranscriber(locale: locale, transcriptionOptions: [], reportingOptions: [],
                                        attributeOptions: [.audioTimeRange, .transcriptionConfidence])
    let analyzer = SpeechAnalyzer(modules: [transcriber])
    let file = try AVAudioFile(forReading: URL(fileURLWithPath: path))
    async let words: [Word] = {
        var found: [Word] = []
        for try await result in transcriber.results {
            for run in result.text.runs {
                let text = String(result.text[run.range].characters).trimmingCharacters(in: .whitespacesAndNewlines)
                guard !text.isEmpty, let range = run.audioTimeRange else { continue }
                found.append(Word(text: text, start_ms: Int(range.start.seconds * 1000),
                                  end_ms: Int(range.end.seconds * 1000),
                                  confidence: run.transcriptionConfidence ?? 0))
            }
        }
        return found
    }()
    if let last = try await analyzer.analyzeSequence(from: file) {
        try await analyzer.finalizeAndFinish(through: last)
    } else {
        await analyzer.cancelAndFinishNow()
    }
    try send(try await words)
}

func box(_ r: CGRect) -> Box {
    Box(x: Int(r.minX * 1000), y: Int((1 - r.maxY) * 1000), w: Int(r.width * 1000), h: Int(r.height * 1000))
}

func look(_ path: String, _ level: VNRequestTextRecognitionLevel) throws {
    // A whole frame can hide one short subtitle, so read both subtitle bands on their own too.
    let areas = [CGRect(x: 0, y: 0, width: 1, height: 1), CGRect(x: 0, y: 0.14, width: 1, height: 0.18),
                 CGRect(x: 0, y: 0.80, width: 1, height: 0.16)]
    let reads = areas.map { area in
        let read = VNRecognizeTextRequest()
        read.recognitionLevel = level
        read.recognitionLanguages = ["en-US"]
        read.usesLanguageCorrection = false
        read.regionOfInterest = area
        return read
    }
    let faces = VNDetectFaceRectanglesRequest()
    try VNImageRequestHandler(url: URL(fileURLWithPath: path)).perform(reads + [faces])
    let text = zip(areas, reads).flatMap { area, read in
        (read.results ?? []).compactMap { seen in
            seen.topCandidates(1).first.map {
                let r = seen.boundingBox
                return Lettering(text: $0.string, confidence: Double($0.confidence),
                                 box: box(CGRect(x: area.minX + r.minX * area.width, y: area.minY + r.minY * area.height,
                                                 width: r.width * area.width, height: r.height * area.height)))
            }
        }
    }
    try send(Frame(text: text, faces: (faces.results ?? []).map { box($0.boundingBox) }))
}

let arguments = Array(CommandLine.arguments.dropFirst())
do {
    if arguments.count == 2, arguments[0] == "hear" {
        try await hear(arguments[1])
    } else if arguments == ["look"] || arguments == ["look", "fast"] {
        while let path = readLine() { try look(path, arguments.count == 2 ? .fast : .accurate) }
    } else {
        exit(64)
    }
} catch {
    FileHandle.standardError.write(Data("\(error)\n".utf8))
    exit(1)
}
