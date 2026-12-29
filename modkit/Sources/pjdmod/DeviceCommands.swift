import Foundation
import PJDModKit

let deviceCommands: [String: Operation] = [
    "device-inspect": { request in
        let files = try request["files"].strings
        try AndroidWork.step("检查", 0, files.count, 0)
        return try ["files": .array(files.enumerated().map { index, path in
            let result = try inspectFormat(URL(fileURLWithPath: path))
            try AndroidWork.step("检查", index + 1, files.count, 0)
            return result
        })]
    },
    "device-chart": { request in
        try backgroundChart(Data(contentsOf: request.url("source")), movie: request["movie"].boolean)
            .write(to: request.output)
        return [:]
    },
    "device-base": { request in
        try buildAndroidBase(images: request.url("images"), profile: request.url("profile"),
                             selected: request["selected"].strings, kit: request["kit"].text, out: request.output,
                             jp: request.get("jp").map { try URL(fileURLWithPath: $0.text) })
    },
    "device-allocate": { request in
        try DeviceBase(request.url("base")).allocate(ledger: request["ledger"].items, songs: request["songs"].items)
    },
    "device-convert": { request in
        let pending = try JSON.object(request["pending"].items.map { (try $0["pid"].text, $0) })
        var bindings = [(String,JSON)](), songs = [JSON]()
        for row in try request["songs"].items {
            let id = try row["id"].text, item = try pending[id], source = try item["label"]
            let fields = try item["song"].pairs.map { ($0.0, try $0.1.text) }
            let refs = try costumeBindings(fields, source: "\(source.text) PV\(row["original"].integer)")
            if try !refs.pairs.isEmpty { bindings.append((id,refs)) }
            songs.append(try .object(row.pairs + [("source",source)]))
        }
        let selection: JSON = ["songs": .array(songs), "moduleBindings": .object(bindings)]
        let (choices, labels) = try MergeInputs.convertSelection(request.url("scratch"), selection: selection, pending: pending,
                                                                  media: request.url("media"), movies: request.url("movies"))
        return ["choices": .array(choices), "bindings": .object(bindings), "labels": .fields(labels)]
    },
    "device-compose": { request in
        let digest = try DeviceBase(request.url("base")).compose(request.url("scratch"),
            out: request.output, choices: request["choices"].items, bindings: request["bindings"], labels: request["labels"].fields)
        return ["sha256": .string(digest)]
    },
    "device-movie": { try deviceMovie($0.url("source"), to: $0.output) },
]
