# Third-party licenses and attribution

Refbound's original code, synthetic fixtures and SVG artwork are distributed under the repository's Apache-2.0 license. The distributions include Refbound source and its frozen development policy. Dependencies are declared in package metadata and are installed separately. Their wheels retain their own licenses and notices. The dependency lock records transitive versions and distribution hashes. The CycloneDX inventory accompanies the private candidate.

## Direct runtime dependencies

| Dependency | Locked version | Declared license or included notices |
| --- | --- | --- |
| FastEmbed | 0.9.1 | Apache-2.0 with LICENSE and NOTICE |
| Griffe | 2.4.1 | ISC |
| markdown-it-py | 4.3.0 | MIT, including a separate markdown-it notice |
| Python MCP SDK | 2.3.0 | MIT, as is the separately installed MCP Types 2.3.0 |
| ONNX Runtime | 1.32.0 | MIT, with native and third-party components covered by upstream notices |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| sqlite-vec | 0.1.9 | Wheel metadata lists MIT and Apache-2.0. Preserve upstream terms and notices for the separately installed native extension. |

Relevant separately installed transitive components include Hugging Face Tokenizers 0.23.3, which is Apache-2.0 upstream, NumPy 2.5.5, which declares BSD-3-Clause and additional bundled notices, and AnyIO 4.16.0, jsonschema 4.26.0, and Pydantic 2.14.4, which declare MIT. Use the component's distribution and upstream notices for any proposed vendoring. [Tokenizers](https://github.com/huggingface/tokenizers/blob/main/LICENSE), [ONNX Runtime](https://github.com/microsoft/onnxruntime/blob/main/ThirdPartyNotices.txt), [sqlite-vec](https://github.com/asg017/sqlite-vec)

## Models and tokenizer artifacts

- The BAAI BGE-small-en-v1.5 embedding model is provisioned from Qdrant's ONNX conversion at `aa8f8b060edb00e03bfdd08813a2949946c8ba55`. The conversion's model card declares MIT. [Pinned conversion](https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q/tree/aa8f8b060edb00e03bfdd08813a2949946c8ba55), [Upstream model card](https://huggingface.co/BAAI/bge-small-en-v1.5)
- The cross-encoder model card upstream identifies Apache-2.0. The pinned Xenova ONNX conversion at `a09144355adeed5f58c8ed011d209bf8ee5a1fec` points upstream. Its separate license and redistribution notices for the exact converted weights and tokenizer assets remain unresolved. [Upstream model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2), [Pinned conversion](https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2/tree/a09144355adeed5f58c8ed011d209bf8ee5a1fec)
- The provisioning command is explicit and downloads pinned files directly from the original hosting location for local use, subject to its terms. The project does not mirror or bundle weights, tokenizer files, configuration assets, or model documentation. Linking and direct provisioning reduce distribution by this repository. They leave attribution, license applicability, and the converted artifacts' downstream rights to be confirmed before public distribution. The [artifact manifest](src/refbound/model_artifacts.py) records the revisions and verified bytes without copying artifacts.

## Evaluation material and brand

The reviewed external corpus is HTTPX 0.27.2 at `609df7ecc0f7cb10a1c998aa9c269bba77337c5f` and 0.28.1 at `26d48e0634e6ee9cdc0533996db289ce4b430177`. The license files are identical, with SHA-256 `4ec59d544f12b5f539a3a716fd321ac58ccd8030b465221f2c880200cdf28d8d`. The [preserved BSD-3-Clause license](docs/licenses/httpx-BSD-3-Clause.txt) accompanies the reviewed references and any locally prepared excerpts. The HTTPX Code of Conduct adapts the PSF policy under CC BY-SA 3.0. The linked Wikimedia proxy diagram is CC0. Neither is included in the candidate distributions. Source anchors and labeled evaluation fixtures stay in Git for audit or in the private review packet. Corpus files and indexes are outside the distributions. [Corpus source and linked-asset review](docs/m2-verification.md), [Python source review](docs/m4-verification.md)

The SVG logo uses original geometry. The wordmark requests Inter from the display environment and falls back to a system sans serif. Inter and JetBrains Mono are design references under the SIL Open Font License 1.1. Font files are not bundled. [Inter license](https://github.com/rsms/inter/blob/master/LICENSE.txt), [JetBrains Mono license](https://github.com/JetBrains/JetBrainsMono/blob/master/OFL.txt)
