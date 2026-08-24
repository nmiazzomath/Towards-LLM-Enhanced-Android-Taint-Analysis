#!/usr/bin/env python3
"""Genera file JSON di 'majority' aggregando percorsi simili tra run.

Esempio:
python scripts/generate_majority_jsons.py \
  --data-path /path/to/3_ResultsLLM_RealWorldApps \
  --model-folders '{"Gemini":"results_gemini-3-flash-preview"}' \
    --output-dir generated/merged_results
"""
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path
import json
import argparse


def normalizeAppId(appId):
    return Path(str(appId)).stem.upper()


def makeAppKey(relative_dir):
    """Crea una chiave unica (categoria, appname) per evitare collisioni tra app omonime in categorie diverse."""
    parts = Path(str(relative_dir)).parts
    if len(parts) >= 2:
        # usa category + testcase folder come chiave composta
        return (parts[0].upper(), parts[-1].upper())
    return ("", parts[0].upper() if parts else str(relative_dir).upper())


def normalizeText(value):
    return " ".join(str(value or "").lower().strip().split())


def buildFlowPair(source, sink):
    return (normalizeText(source), normalizeText(sink))


def buildFlowRecord(source, sink, reasoning=""):
    return {
        "source":    normalizeText(source),
        "sink":      normalizeText(sink),
        "reasoning": normalizeText(reasoning),
    }


def getRecordPair(record):
    return (record["source"], record["sink"])


def computeTextSimilarity(leftText, rightText):
    if not leftText and not rightText:
        return 1.0
    if not leftText or not rightText:
        return 0.0
    return SequenceMatcher(None, leftText, rightText).ratio()


def computeFlowSimilarity(leftRecord, rightRecord, sourceWeight, sinkWeight, reasoningWeight):
    sourceScore    = computeTextSimilarity(leftRecord["source"], rightRecord["source"])
    sinkScore      = computeTextSimilarity(leftRecord["sink"], rightRecord["sink"])
    reasoningScore = computeTextSimilarity(leftRecord["reasoning"], rightRecord["reasoning"])

    return (
        sourceWeight    * sourceScore
        + sinkWeight    * sinkScore
        + reasoningWeight * reasoningScore
    )


def getRepresentativeRecord(records):
    return max(records, key=lambda record: len(record["source"]) + len(record["sink"]) + len(record["reasoning"]))


def clusterSimilarRecords(recordsByRun, threshold, sourceWeight, sinkWeight, reasoningWeight):
    clusters = []

    for runId, records in recordsByRun.items():
        for record in records:
            bestCluster = None
            bestScore   = 0.0

            for cluster in clusters:
                if runId in cluster["runIds"]:
                    continue

                clusterScore = max(computeFlowSimilarity(record, otherRecord, sourceWeight, sinkWeight, reasoningWeight) for otherRecord in cluster["records"])
                if clusterScore > bestScore:
                    bestScore   = clusterScore
                    bestCluster = cluster

            if bestCluster is not None and bestScore >= threshold:
                bestCluster["records"].append(record)
                bestCluster["runIds"].add(runId)
                bestCluster["scores"].append(bestScore)
            else:
                clusters.append({
                    "records": [record],
                    "runIds":  {runId},
                    "scores":  [1.0],
                })

    for cluster in clusters:
        cluster["representative"] = getRepresentativeRecord(cluster["records"])
        cluster["support"]        = len(cluster["runIds"])
        cluster["avgSimilarity"]  = sum(cluster["scores"]) / len(cluster["scores"])

    return clusters


def computeRequiredRunSupport(runCount):
    if runCount <= 1:
        return 1
    return (runCount // 2) + 1


def getEntityLabel(entity, idKey):
    if not entity:
        return ""

    if entity.get("api_call"):
        return entity["api_call"]

    className = entity.get("class_name")
    method    = entity.get("method")
    if className and method:
        return "{}.{}".format(className, method)

    return entity.get("description") or entity.get(idKey) or ""


def extractLlmRecords(payload):
    records = []

    for item in payload.get("results", []):
        if not isinstance(item, dict):
            continue
        if item.get("source") and item.get("sink"):
            reasoning = "{} {}".format(item.get("reason", ""), item.get("full_path", ""))
            records.append(buildFlowRecord(item["source"], item["sink"], reasoning))

    sourcesById = {
        source.get("source_id"): source
        for source in payload.get("sources", [])
        if isinstance(source, dict)
    }
    sinksById = {
        sink.get("sink_id"): sink
        for sink in payload.get("sinks", [])
        if isinstance(sink, dict)
    }

    for item in payload.get("taint_flows", []):
        if not isinstance(item, dict):
            continue

        source = getEntityLabel(sourcesById.get(item.get("source_id")), "source_id") or item.get("source_id")
        sink   = getEntityLabel(sinksById.get(item.get("sink_id")), "sink_id") or item.get("sink_id")

        if source and sink:
            records.append(buildFlowRecord(source, sink, item.get("description", "")))

    return records


def loadTemplatePayload(modelPath, modelFolder, rel_dir, orig_name):
    """Carica il template cercando nella directory relativa corretta (categoria inclusa)."""
    modelDir = Path(modelPath) / modelFolder
    search_dir = modelDir / rel_dir
    for resultPath in sorted(search_dir.glob("promptA_run*.json")):
        try:
            with open(resultPath, "r", encoding="utf-8") as file:
                return json.load(file)
        except json.JSONDecodeError:
            continue
    return {}


def buildGlmMajorityPayload(templatePayload, app, majorityClusters, requiredRunSupport, flowSimilarityThreshold):
    payload = {
        "apk_sha256": templatePayload.get("apk_sha256", app.lower()),
        "results": [],
    }

    for index, cluster in enumerate(majorityClusters, start=1):
        representative = cluster["representative"]
        payload["results"].append({
            "source": representative["source"],
            "sink": representative["sink"],
            "reason": representative["reasoning"],
            "support_runs": sorted(cluster["runIds"]),
            "avg_similarity": round(cluster["avgSimilarity"], 3),
        })

    payload["metadata"] = {
        "aggregation": "majority_similarity",
        "required_run_support": requiredRunSupport,
        "similarity_threshold": flowSimilarityThreshold,
        "total_majority_flows": len(payload["results"]),
    }
    return payload


def buildQwenMajorityPayload(templatePayload, app, majorityClusters, requiredRunSupport, flowSimilarityThreshold):
    payload = {
        "apk_sha256": templatePayload.get("apk_sha256", app.lower()),
        "sources": [],
        "sinks": [],
        "taint_flows": [],
    }

    sourceIds = {}
    sinkIds   = {}

    for index, cluster in enumerate(majorityClusters, start=1):
        representative = cluster["representative"]
        sourceLabel    = representative["source"]
        sinkLabel      = representative["sink"]

        if sourceLabel not in sourceIds:
            sourceId = "SRC{:03d}".format(len(sourceIds) + 1)
            sourceIds[sourceLabel] = sourceId
            payload["sources"].append({
                "source_id": sourceId,
                "description": sourceLabel,
            })

        if sinkLabel not in sinkIds:
            sinkId = "SNK{:03d}".format(len(sinkIds) + 1)
            sinkIds[sinkLabel] = sinkId
            payload["sinks"].append({
                "sink_id": sinkId,
                "description": sinkLabel,
            })

        payload["taint_flows"].append({
            "flow_id": "FLOW{:03d}".format(index),
            "source_id": sourceIds[sourceLabel],
            "sink_id": sinkIds[sinkLabel],
            "description": representative["reasoning"],
            "support_runs": sorted(cluster["runIds"]),
            "avg_similarity": round(cluster["avgSimilarity"], 3),
        })

    payload["metadata"] = {
        "aggregation": "majority_similarity",
        "required_run_support": requiredRunSupport,
        "similarity_threshold": flowSimilarityThreshold,
        "total_majority_flows": len(payload["taint_flows"]),
    }
    return payload


def buildMajorityPayload(modelPath, modelFolder, rel_dir, orig_name, majorityClusters, requiredRunSupport, flowSimilarityThreshold):
    templatePayload = loadTemplatePayload(modelPath, modelFolder, rel_dir, orig_name)

    if "taint_flows" in templatePayload:
        return buildQwenMajorityPayload(templatePayload, orig_name, majorityClusters, requiredRunSupport, flowSimilarityThreshold)

    return buildGlmMajorityPayload(templatePayload, orig_name, majorityClusters, requiredRunSupport, flowSimilarityThreshold)


def loadModelRuns(modelPath, modelFolder):
    modelDir = Path(modelPath) / modelFolder
    # Key: (category, appname) tuple — evita collisioni tra omonimi in categorie diverse
    runsByApp = defaultdict(dict)
    invalidJsonList = []
    # appMeta: (category, appname) -> {"orig_name": str, "relative_dir": Path}
    appMeta = {}

    for resultPath in sorted(modelDir.glob("**/promptA_run*.json")):
        origAppName = resultPath.parent.name
        runId = resultPath.stem.replace("promptA_run", "")

        try:
            rel = resultPath.parent.relative_to(modelDir)
        except Exception:
            rel = resultPath.parent

        appKey = makeAppKey(rel)

        try:
            with open(resultPath, "r", encoding="utf-8") as file:
                runsByApp[appKey][runId] = extractLlmRecords(json.load(file))
        except json.JSONDecodeError:
            invalidJsonList.append(str(resultPath))

        if appKey not in appMeta:
            appMeta[appKey] = {"orig_name": origAppName, "relative_dir": rel}

    # Scopre anche directory senza JSON validi
    try:
        for category_dir in sorted([p for p in modelDir.iterdir() if p.is_dir()]):
            try:
                for app_dir in sorted([p for p in category_dir.iterdir() if p.is_dir()]):
                    try:
                        rel = app_dir.relative_to(modelDir)
                    except Exception:
                        rel = app_dir
                    appKey = makeAppKey(rel)
                    if appKey not in appMeta:
                        appMeta[appKey] = {"orig_name": app_dir.name, "relative_dir": rel}
            except PermissionError:
                continue
    except FileNotFoundError:
        pass

    return dict(runsByApp), invalidJsonList, appMeta


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-path", required=True, help="Base path containing model result folders")
    parser.add_argument("--model-folders", required=True, help='JSON string mapping display names to folder names, e.g. "{\"Gemini\":\"results_gemini-3-flash-preview\"}"')
    parser.add_argument("--output-dir", default="generated/merged_results", help="Where to save majority JSONs")
    parser.add_argument("--similarity-threshold", type=float, default=0.62)
    parser.add_argument("--source-weight", type=float, default=0.35)
    parser.add_argument("--sink-weight", type=float, default=0.35)
    parser.add_argument("--reasoning-weight", type=float, default=0.30)

    args = parser.parse_args()

    modelFolders = json.loads(args.model_folders)
    dataPath = Path(args.data_path)
    outputPath = Path(args.output_dir)
    outputPath.mkdir(parents=True, exist_ok=True)

    savedJsonFiles = []

    for modelName, modelFolder in modelFolders.items():
        print(f"--- Processing model: {modelName}")
        runsByApp, invalidJsonList, appMeta = loadModelRuns(dataPath, modelFolder)

        allAppKeys = sorted(set(appMeta.keys()) | set(runsByApp.keys()))
        for appKey in allAppKeys:
            runs = runsByApp.get(appKey, {})
            requiredRunSupport = computeRequiredRunSupport(len(runs))
            clusters = clusterSimilarRecords(runs, args.similarity_threshold, args.source_weight, args.sink_weight, args.reasoning_weight)
            majorityClusters = [c for c in clusters if c["support"] >= requiredRunSupport]

            meta = appMeta.get(appKey, {})
            rel_dir = meta.get("relative_dir") or Path(appKey[1] if isinstance(appKey, tuple) else appKey)
            orig_name = meta.get("orig_name") or (appKey[1] if isinstance(appKey, tuple) else appKey)

            # Ricostruisce il percorso di output preservando categoria e testcase
            parts = Path(str(rel_dir)).parts
            top_category    = parts[0]  if len(parts) > 0 else str(rel_dir)
            testcase_folder = parts[-1] if len(parts) > 1 else parts[0]

            modelExportPath = (
                outputPath
                / sanitizeFileName(modelName)
                / sanitizeFileName(top_category)
                / sanitizeFileName(testcase_folder)
            )
            modelExportPath.mkdir(parents=True, exist_ok=True)

            payload = buildMajorityPayload(dataPath, modelFolder, rel_dir, orig_name, majorityClusters, requiredRunSupport, args.similarity_threshold)
            outputFile = modelExportPath / f"{sanitizeFileName(orig_name)}.json"
            with open(outputFile, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
            savedJsonFiles.append(str(outputFile))

        print(f"------ Apps loaded: {len(runsByApp)}")
        print(f"------ Invalid JSON files: {len(invalidJsonList)}")

    print(f"--- 💾 Saved Majority JSON files : {len(savedJsonFiles)}")


def sanitizeFileName(value):
    safeValue = "".join(char if char.isalnum() or char in ["-", "_"] else "_" for char in str(value))
    return safeValue.strip("_")


if __name__ == "__main__":
    main()