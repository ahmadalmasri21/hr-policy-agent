"""Decides whether a query written by the model may run.

Row-level security limits the rows, but it trusts app.employee_id, and a SELECT can change
that setting by calling set_config(). So a query is parsed first, and only runs if everything
in it is on the lists below. pglast is Postgres's own parser, so it reads a query the same
way the server will.
"""

from collections.abc import Iterator

from pglast import ast, parse_sql
from pglast.parser import ParseError

TABLES = frozenset({
    "employees", "salaries", "current_salary", "leave_balances", "leave_requests",
    "leave_types", "tickets", "departments", "directory",
})

FUNCTIONS = frozenset({
    # totals
    "count", "sum", "avg", "min", "max", "string_agg",
    # numbers
    "round", "abs", "ceil", "floor",
    # dates, timezone is AT TIME ZONE
    "extract", "date_part", "date_trunc", "make_date", "age", "now", "to_char", "timezone", "overlaps",
    # text
    "lower", "upper", "length", "btrim", "concat", "concat_ws", "left", "right", "replace", "split_part",
    # window functions
    "row_number", "rank", "dense_rank", "lag", "lead", "first_value", "last_value",
})

# The parts a plain SELECT is made of. INSERT, SELECT INTO, FOR UPDATE and functions in FROM
# have node types of their own, which aren't here.
NODES = (
    ast.SelectStmt, ast.ResTarget, ast.ColumnRef, ast.A_Star, ast.Alias,
    ast.RangeVar, ast.RangeSubselect, ast.JoinExpr, ast.WithClause, ast.CommonTableExpr,
    ast.A_Const, ast.Integer, ast.Float, ast.String, ast.Boolean, ast.TypeCast, ast.TypeName,
    ast.A_Expr, ast.BoolExpr, ast.NullTest, ast.BooleanTest, ast.A_ArrayExpr, ast.SubLink,
    ast.CaseExpr, ast.CaseWhen, ast.CoalesceExpr, ast.MinMaxExpr, ast.SQLValueFunction,
    ast.FuncCall, ast.WindowDef, ast.SortBy, ast.GroupingSet,
)


class QueryRejected(ValueError):
    """The query won't run. The message tells the model what to change."""


def check_query(sql: str) -> None:
    try:
        statements = parse_sql(sql)
    except ParseError as e:
        raise QueryRejected(f"This isn't valid SQL: {e.args[0]}") from e
    if len(statements) != 1 or not isinstance(statements[0].stmt, ast.SelectStmt):
        raise QueryRejected("Send exactly one SELECT statement.")

    query = statements[0].stmt
    for node in _walk(query):
        if not isinstance(node, NODES):
            raise QueryRejected(f"{type(node).__name__} isn't allowed, write a plain SELECT.")
        if isinstance(node, ast.FuncCall):
            _check_function(node)
        if isinstance(node, ast.WithClause) and (node is not query.withClause or node.recursive):
            raise QueryRejected("Use WITH only at the start of the query, and not WITH RECURSIVE.")
    _check_tables(query)


def _walk(*nodes) -> Iterator[ast.Node]:
    """These nodes and everything below them."""
    todo = list(nodes)
    while todo:
        item = todo.pop()
        if isinstance(item, tuple):
            todo.extend(item)
        elif isinstance(item, ast.Node):
            yield item
            todo.extend(getattr(item, field) for field in item)


def _check_function(call: ast.FuncCall) -> None:
    *schema, name = [part.sval for part in call.funcname]
    # the parser itself writes EXTRACT(...) as pg_catalog.extract(...)
    if name not in FUNCTIONS or schema not in ([], ["pg_catalog"]):
        raise QueryRejected(f"The function {name}() isn't allowed.")


def _check_tables(query: ast.SelectStmt) -> None:
    # A WITH name only counts for what comes after it. Before that, the same name can still
    # mean a real table.
    known = set(TABLES)
    ctes = query.withClause.ctes if query.withClause else ()
    for cte in ctes:
        _check_names(_walk(cte.ctequery), known)
        known.add(cte.ctename)
    _check_names(_walk(*(getattr(query, field) for field in query if field != "withClause")), known)


def _check_names(nodes: Iterator[ast.Node], known: set[str]) -> None:
    for table in nodes:
        if not isinstance(table, ast.RangeVar):
            continue
        allowed = TABLES if table.schemaname == "hr" else known if table.schemaname is None else ()
        if table.catalogname or table.relname not in allowed:
            name = ".".join(filter(None, (table.schemaname, table.relname)))
            raise QueryRejected(f"There is no table {name}. You can use: {', '.join(sorted(TABLES))}.")
