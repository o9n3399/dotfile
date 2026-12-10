# Error Handling Checks

Silent failures turn a crash into wrong data that nobody notices (from ECC silent-failure-hunter).

- **Swallowed errors** — empty `catch {}`, `catch` that only logs then continues as if it succeeded
- **Hiding fallbacks** — `.catch(() => [])`, `?? 0`, `|| {}` on a failed call, so callers can't tell "empty" from "failed"
- **Lost cause** — `throw new Error('failed')` dropping the original error/stack, or rethrowing a generic type
- **Floating promises** — async call not awaited/returned, so its rejection is never handled
- **Partial writes** — multi-step DB/external writes without a transaction or compensation when a later step fails; in a saga, a step with no compensating action, or a compensation whose own failure is swallowed
- **No timeout** — network, NATS or external API call without a timeout, so a hung dependency blocks the caller or a queue consumer forever
- **Error as value** — a failure turned into `null`, `false` or an empty list with no log, so the caller treats it as "nothing found"
- **Weak logs** — error logged without the id/input needed to debug it, or at the wrong level
