# Legal answer evaluation

The repository does not include invented evaluation questions. Have a qualified legal reviewer build a 100–200 question set and label the expected source-version IDs, citations, answer support, temporal status, and whether the system should abstain.

Use `python -m evaluation.evaluate path/to/reviewed-results.jsonl`. Each result row must contain:

```json
{"expected_version_ids":["..."],"retrieved_version_ids":["..."],"expected_citations":["..."],"actual_citations":["..."],"answer_supported":true,"temporal_match":true,"expected_abstain":false,"actual_abstain":false}
```

The evaluator reports retrieval hit rate, citation precision/recall, answer support, temporal accuracy, and abstention accuracy. It stores no user queries. Metrics are not a substitute for legal review.
