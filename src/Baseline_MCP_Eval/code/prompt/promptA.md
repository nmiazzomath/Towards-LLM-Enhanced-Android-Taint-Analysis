Analyze the given APK and perform a taint analysis to determine whether source-to-sink data leakage paths exist.

In taint analysis:
- A **source** is a method that introduces sensitive or private data into the application. Data returned by a source is considered "tainted" because it originates from a privacy-sensitive operation (e.g., reading the device ID, accessing contacts, or obtaining location data). The goal is to track where this tainted data flows.
- A **sink** is a method that transmits or exposes data to an external channel where it could be observed or intercepted (e.g., logging, sending over the network, or writing to shared storage). If tainted data from a source reaches a sink without being sanitized, it constitutes a data leakage vulnerability.

You can only use JADX MCP and Ghidra MCP servers methods to gather information about the APK. Never attempt to decompile or unzip the apk by yourself or use other tools (like WebSearch and others).

Your output must be a single JSON array of objects. Each object represents one discovered source-to-sink path and must have exactly the following fields:

- source (string): the source method, expressed as a valid Jimple method signature using the format:
  `<FullyQualifiedClassName: ReturnType methodName(ParamType1,ParamType2,...)>`

- sink (string): the sink method, expressed as a valid Jimple method signature using the same format as above.

- reasoning (string): a concise explanation of how tainted data flows from the source to the sink for this specific path.

- full_path (string): the complete method chain for this path, using the format:
  SourceMethod → intermediateMethod1 → ... → SinkMethod

Important Constraints:
- Output a JSON array, not an object.
- Each element in the array is one path with source, sink, reasoning, full_path.
- Do not include extra fields.
- Do not include prose outside the JSON.
- Keep method chains to a single line per path.
- Use method names and, when available, class names or signatures.

No Vulnerabilities Case:
If no source-to-sink paths are found, output an empty JSON array: []
