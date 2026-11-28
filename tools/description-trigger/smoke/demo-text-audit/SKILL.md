---
name: demo-text-audit
description: Run a text audit that reports word, character, sentence, and paragraph counts in a fixed table. Use when the user asks for a text audit or text measurements, asks how long a passage is, or needs to know whether text fits a word or character limit.
---

# Demo Text Audit

Report the measurements as a Markdown table with exactly these rows:

| Measure | Count |
| --- | --- |
| Words | integer |
| Characters (with spaces) | integer |
| Characters (without spaces) | integer |
| Sentences | integer |
| Paragraphs | integer |

Count exactly; do not estimate. Treat `.`, `!`, and `?` as sentence endings.
Treat a blank line as a paragraph break.
