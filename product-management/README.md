# Product Management System

This directory tracks FeedFunnel's feature development using a sprint-based workflow adapted from the JobAgent project.

## Structure

```
product-management/
├── README.md                  ← This file
├── current-sprint.md          ← Active sprint with ICE-scored items
├── backlog.md                 ← Full feature/improvement backlog
├── lessons.md                 ← Post-mortem entries (failure → prevention)
└── features/                  ← Feature documentation (one per shipped item)
```

## Workflow

1. **Start**: Read `current-sprint.md`, pick the next incomplete item
2. **Plan**: Write a plan for multi-file changes or new integrations
3. **Tests first**: Write tests before implementation code
4. **Implement**: Minimal code to make tests pass
5. **Verify**: Run tests, confirm green
6. **Commit**: Atomic commit, clear message
7. **Document**: Create/update feature doc in `features/`
8. **Update sprint**: Mark item complete

## Scoring Rubric

Items in the sprint are scored by **ICE** (Impact × Confidence × Ease), each 1–5:

| Factor | 1 | 2 | 3 | 4 | 5 |
|--------|---|---|---|---|---|
| **Impact** | Cosmetic | Minor friction | Meaningful UX/perf gain | Conversion/retention move | Core feature or blocking bug |
| **Confidence** | Guess | Hypothesis | We know it works | Evidence-backed | User-reported repeatedly |
| **Ease** | Multi-day (L) | 1–2 days (M) | Hours (S) | <1 hour (XS) | Trivial |

Max score: 125. Pull higher-scored items first.
