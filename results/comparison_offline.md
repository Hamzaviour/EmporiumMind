# Reasoning technique comparison (offline, 5 runs x 8 cases)

| Technique | Correctness % | Validity % | Optimality % | Consistency % | Exec time (s) | Steps | LLM calls | Tool calls | Tokens |
|---|---|---|---|---|---|---|---|---|---|
| Input-Output (zero-shot) | 7.5 | 75.0 | 67.5 | 22.5 | 1.216 | 1 | 1 | 0 | 1,101 |
| Chain of Thought | 30.0 | 92.5 | 87.8 | 37.5 | 2.836 | 6.9 | 1 | 0 | 1,274 |
| Few-Shot CoT | 45.0 | 97.5 | 93.7 | 52.5 | 2.971 | 7 | 1 | 0 | 1,554 |
| CoT + Self-Consistency | 32.5 | 92.5 | 87.4 | 35.0 | 14.221 | 34.2 | 5 | 0 | 6,374 |
| Tree of Thought | 75.0 | 100.0 | 97.6 | 42.5 | 26.115 | 8.1 | 14.1 | 0 | 17,139 |
| ReAct | 30.0 | 100.0 | 94.0 | 30.0 | 14.769 | 9.7 | 9.7 | 8.7 | 9,064 |
| ReAct + Reflection | 72.5 | 100.0 | 98.2 | 55.0 | 23.571 | 13.4 | 15.0 | 14.0 | 13,451 |

## Correctness per test case (%)

| Case | Input-Output (zero-shot) | Chain of Thought | Few-Shot CoT | CoT + Self-Consistency | Tree of Thought | ReAct | ReAct + Reflection |
|---|---|---|---|---|---|---|---|
| TC1 | 0 | 40 | 80 | 20 | 80 | 40 | 80 |
| TC2 | 0 | 0 | 0 | 40 | 80 | 40 | 80 |
| TC3 | 0 | 0 | 0 | 0 | 40 | 0 | 100 |
| TC4 | 0 | 20 | 20 | 0 | 100 | 20 | 60 |
| TC5 | 0 | 40 | 100 | 60 | 80 | 20 | 40 |
| TC6 | 60 | 100 | 100 | 80 | 100 | 20 | 80 |
| TC7 | 0 | 40 | 60 | 60 | 60 | 40 | 60 |
| TC8 | 0 | 0 | 0 | 0 | 60 | 60 | 80 |

## Zero-shot vs Few-shot intent extraction (%)

| Mode | Needs | Budget | Party | Avoid | Fully correct | Avg tokens |
|---|---|---|---|---|---|---|
| zero_shot | 47.2 | 50.0 | 58.3 | 91.7 | 38.9 | 130 |
| few_shot | 91.7 | 100.0 | 100.0 | 100.0 | 91.7 | 406 |