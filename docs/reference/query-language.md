# Query language

Use the Tree tab's search box to filter files and folders in the current scan.
Type a word to match a name containing it. For example, `report[1]` matches
`Report[1].pdf`. Quote a phrase such as `"annual report"` to match it as a unit.

Separate conditions with spaces to require all of them. Use `OR` to accept either
side, `-` to exclude a match, and parentheses to group expressions. Negation binds
tighter than spaces, and spaces bind tighter than `OR`. Commas give alternatives
with the same field and operator.

| Query | Matches |
| --- | --- |
| `size>1GB ext:iso,img` | ISO or IMG entries larger than 1 GB |
| `modified>2y -path:**/node_modules/**` | Entries older than two years outside a `node_modules` subtree |
| `type:dir files=0` | Directories whose file count is zero |
| `flag:hardlink` | Additional hard-link entries marked as duplicates by the scan |
| `regex:"^IMG_\d{4}\.jpe?g$"` | Camera filenames with four digits |
| `(ext:pdf OR ext:docx) -draft` | PDFs or Word documents without “draft” in the name |

| Fields | Accepted values |
| --- | --- |
| `size`, `alloc` | Logical or allocated bytes. Append B, KB, MB, GB, TB, KiB, MiB, GiB or TiB. |
| `files` | Nonnegative file count. |
| `name`, `path`, `ext`, `owner` | Globs. Use forward slashes in path patterns. `ext:""` matches entries with no extension. |
| `regex` | A PCRE2 pattern matched against the name. It ignores case by default. Use `(?-i)` for case-sensitive matching. |
| `modified`, `created`, `accessed` | A date at system-local midnight (`YYYY-MM-DD`) or an age in days, weeks, months or years. |
| `type` | `file` or `dir`. |
| `flag` | A scan flag such as `hidden`, `sparse`, `symlink`, `mount_point` or `hardlink`. |

Text fields accept `:` or `=`. Numeric and time fields also accept `<`, `<=`,
`>=`, and `>`. The Tree search uses binary multipliers by default (1 KB = 1,024
bytes). Python callers can pass `si=True` to use decimal multipliers for KB through
TB. IEC units always use binary multipliers.

With ages, `modified>1y` means older than one year and `modified<7d` means newer
than seven days. An age month is 30 days and an age year is 365 days. Timestamp
comparisons use whole Unix seconds. The native view resolves owner data on
demand according to the scan's owner policy.

Quote text containing spaces, punctuation used by the grammar, or the reserved
word `OR`. Double quotes and backslashes inside a quoted value can be escaped as
`\"` and `\\`. JSON string escapes work in quoted values. Other backslash
sequences, such as `\d`, are passed through to the pattern engine.

The search box keeps the previous filter when parsing fails and points to the
problem in the query. Queries allow up to 32 levels of nesting. Regular
expressions have a 1 MiB pattern size limit and a 1 MiB compilation budget.

Python callers can import `dafree.query.parse` and use `Query.to_filter_spec()` to
produce a native filter description. `QueryError.span` is a half-open range in
the original Python string. `str(query)` produces equivalent syntax. Relative
ages are resolved using the clock at parse time, which tests and other callers
can supply via `now`.

## Find results

Open **Find** after a scan to run the same grammar in the background. The
breadcrumb shows the scope. Types and Age can open a query within their own
scope. Results are ordered by descending logical size, with equal sizes ordered
by node ID. The app shows the first 100,000 matches and reports the exact total
when more match. Press Enter on a result to select it in Tree.

Use `dafree find PATH QUERY` in a terminal. Quote the entire query so that your
shell passes its spaces and operators through to the app. See the
[CLI guide](../cli.md#find) for output and exit status.
