# JoinBudget

**Predict what a CSV join will do to your row count and spending totals.**

An order can match several entries in a supplier directory. A spreadsheet merge then repeats its full value for every match. A missing supplier can hide that error by dropping an order of equal value. JoinBudget reports both effects separately before you build the joined file.

Use it for procurement reports, data imports or automated checks on a lookup table. It runs locally with Python's standard library and prints aggregates without copying key values to the report.

## Try it in two minutes

1. Install [Python](https://www.python.org/downloads/) 3.10 or newer. Download this repository as a ZIP and extract it. Open a terminal in the folder containing this README. On Windows you can use `py` in place of `python`. On macOS or Linux try `python3`.
2. Check your version with `python --version`. The example works from the source folder without installing packages.
3. Inspect the synthetic [orders](examples/orders.csv) and [suppliers](examples/suppliers.csv). The orders use supplier A twice for $120 and $80. The directory lists A in two regions. Supplier C has no match.
4. Run this command on one line.

```sh
python -m joinbudget examples/orders.csv examples/suppliers.csv --key supplier --right-key vendor --amount amount
```

```text
left: rows=4  blank_rows=0  distinct_keys=3  duplicate_keys=1  unmatched_rows=1
right: rows=4  blank_rows=0  distinct_keys=3  duplicate_keys=1  unmatched_rows=1
matched_keys: 2
many_to_many_keys: 1
largest_key_pairs: 4
rows: inner=5  left=6  right=6  full=7
cents: input=29000  unmatched=4000  repeated=20000  left=49000  inner=45000
```

Two distinct suppliers match across the files (`matched_keys: 2`). A **left join** keeps every order and produces six rows totaling $490. An **inner join** keeps only matching pairs, losing $40 for C and producing $450. Both repeat $200. The input was $290. Check whether region belongs in the key before removing either directory entry.

5. Repeat the command with `--unique right --max-rows 4 --json`. Expect exit code 1 and two violations. That is the intended signal to pause the report.

## When region belongs in the key

Fictional supplier Blue Finch has one [office per region](examples/regional_suppliers.csv). Its two [orders](examples/regional_orders.csv) are $35 in the East and $65 in the West. Joining on supplier alone matches each order to both offices. The four rows total $200.

```sh
python -m joinbudget examples/regional_orders.csv examples/regional_suppliers.csv --key supplier --amount amount
```

```text
left: rows=2  blank_rows=0  distinct_keys=1  duplicate_keys=1  unmatched_rows=0
right: rows=2  blank_rows=0  distinct_keys=1  duplicate_keys=1  unmatched_rows=0
matched_keys: 1
many_to_many_keys: 1
largest_key_pairs: 4
rows: inner=4  left=4  right=4  full=4
cents: input=10000  unmatched=0  repeated=10000  left=20000  inner=20000
```

If each order belongs to the office in its own region, repeat `--key` to match both fields. Now each order matches once, preserving the two rows and their $100 total.

```sh
python -m joinbudget examples/regional_orders.csv examples/regional_suppliers.csv --key supplier --key region --amount amount
```

```text
left: rows=2  blank_rows=0  distinct_keys=2  duplicate_keys=0  unmatched_rows=0
right: rows=2  blank_rows=0  distinct_keys=2  duplicate_keys=0  unmatched_rows=0
matched_keys: 2
many_to_many_keys: 0
largest_key_pairs: 1
rows: inner=2  left=2  right=2  full=2
cents: input=10000  unmatched=0  repeated=0  left=10000  inner=10000
```

Use region only when it identifies the intended office in both files. A shipping region may differ from the region that manages the order.

## Use your own data

Export each sheet as UTF-8 CSV with a single row of unique, nonempty column names. Put the transactions first and the lookup table second. Quote file names containing spaces. No configuration file or account is required.

| Option | Meaning |
| --- | --- |
| `--key id` | Required. Repeat for multiple fields, e.g. `--key id --key region`. |
| `--right-key code` | Defaults to the left names. When different, supply all right names in matching order. |
| `--delimiter` | Both files use the same separator. Choose comma (default), tab, pipe or semicolon. |
| `--blanks error` | Stop on an empty key component. Default `unmatched` keeps those rows out of matches and uniqueness checks. |
| `--amount total` | Optional left column, one currency. Use 1–18 ASCII digits, optional leading minus and optional decimal point followed by one or two digits. No thousands separators. |
| `--join` and `--max-rows` | Cap the selected output size. Choose left (default), inner, right or full. All four counts always appear. |
| `--max-unmatched-left 0` | Fail if any left row lacks a match. |
| `--unique` | Require unique nonblank keys on left, right or both, including keys without matches. |
| `--json` | One JSON object with the API fields plus a violations list. |

Exit codes are 0 for a completed check within limits, 1 for any exceeded limit and 2 for invalid arguments or unreadable or malformed input. Limits are inclusive. Without limits the tool describes the join and does not decide whether it is appropriate.

## Install as a library

From the source directory, create an isolated environment with `python -m venv .venv`. Activate it with `source .venv/bin/activate` on macOS or Linux, or `.venv\Scripts\activate.bat` in Windows Command Prompt. Run `python -m pip install .` to enable the `joinbudget` command in that environment. Installation may fetch build tools. Runtime has no third-party dependencies.

```python
from joinbudget import analyze

report = analyze(
    "examples/orders.csv",
    "examples/suppliers.csv",
    keys=["supplier"],
    right_keys=["vendor"],
    amount="amount",
)
assert report["rows"]["full"] == 7
assert report["matched_keys"] == 2
assert report["cents"]["repeated"] == 20000
```

The function takes paths, keyword-only key lists, optional amount, a literal delimiter character and the same blank policy as the CLI. It raises `joinbudget.InputError` for input errors. The top-level integer `matched_keys` counts each distinct key present on both sides once, regardless of the number of matching rows. A composite key with any empty component never contributes to this count. Money uses integer cents. Credits reduce totals, so repeated and unmatched amounts are signed net values. Use uniqueness and unmatched checks even when the totals balance.

## How it works

The CLI parses options, the CSV reader validates each record, and the library builds one frequency table per file. For a key occurring L and R times, there are L × R matching pairs. The largest product appears as `largest_key_pairs`. A many-to-many key has both counts above one. Right and full joins retain unmatched right rows, while full also keeps unmatched left rows. Duplicate counts refer to distinct repeated keys.

For each matching key, the left subtotal repeats R − 1 extra times. No joined rows are built. For fixed-width records, expected time is linear in input size and memory grows with distinct keys plus the largest record.

## Limits and maintenance

- Exact text equality preserves spaces, case and leading zeros. Your database or spreadsheet must use equivalent rules. Empty strings never match. Literal NULL is text.
- No Excel workbooks, locale conversion, fuzzy matching, mixed currencies or automatic fixes. Python CSV field limits apply. Very large key sets may exhaust memory. Aggregate totals can still be confidential.
- Run `python -m unittest discover -v` from the source root. Tests compare against SQLite and verify the example output.
- A future priority is an optional disk-backed index. See [contribution guide](CONTRIBUTING.md), [security](SECURITY.md) and [release notes](CHANGELOG.md).

Developed with AI assistance for implementation, tests and documentation. Distributed under the [MIT License](LICENSE).
