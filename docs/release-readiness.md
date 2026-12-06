# Public-release readiness

The v0.1.0 candidate is private. Public release remains **NO_GO**.

| Gate | State |
| --- | --- |
| Independent review of calibration, held-out and structural labels | Required. Use the source-only review packet. |
| Freeze approved label revisions and run held-out evaluation | Blocked on independent review. Apply the predeclared criteria. |
| Resolve Xenova ONNX and tokenizer attribution and distribution terms | Pending for public distribution. Candidate packages contain no model assets. |
| Resolve the preliminary name collision | A public GitHub repository uses RefBound. PyPI's exact name lookup returned 404. Trademark clearance remains pending. |
| Engineering, security and installation checks | See the candidate report and commit-specific CI. |
| Public publication | Requires explicit maintainer approval after the other gates. |

The versioned notes describe the candidate. The external artifact manifest binds built files to the tested commit. See [M6 verification](m6-verification.md), [evaluation protocol](evaluation.md), [third-party notices](../THIRD_PARTY_NOTICES.md), and [release notes](release-notes.md).
