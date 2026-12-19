import unittest

from ordiva.core.dsl import (
    BinOp,
    BoolLit,
    BoolOp,
    Compare,
    IntLit,
    Limits,
    Neg,
    T1Module,
    Var,
    eval_bool,
    eval_int,
    validate_bool_expr,
    validate_int_expr,
    validate_module,
)
from ordiva.core.errors import DslError


class ExpressionEvaluationTests(unittest.TestCase):
    def test_integer_arithmetic_and_negation(self):
        expression = BinOp(
            "+",
            BinOp("*", IntLit(2), Var("x")),
            Neg(BinOp("-", IntLit(10), IntLit(3))),
        )
        self.assertEqual(eval_int(expression, {"x": 4}), 1)
        self.assertEqual(eval_int(Neg(Var("x")), {"x": 4}), -4)

    def test_all_comparison_operators(self):
        cases = {
            "==": (3, 3, True),
            "!=": (3, 4, True),
            "<": (3, 4, True),
            "<=": (3, 3, True),
            ">": (5, 4, True),
            ">=": (3, 4, False),
        }
        for op, (left, right, expected) in cases.items():
            with self.subTest(op=op):
                self.assertIs(
                    eval_bool(Compare(op, IntLit(left), IntLit(right)), {}),
                    expected,
                )

    def test_boolean_and_or_not_and_literals(self):
        truth = Compare(">", Var("x"), IntLit(0))
        self.assertIs(eval_bool(BoolLit(True), {}), True)
        self.assertIs(eval_bool(BoolOp("not", (truth,)), {"x": 1}), False)
        self.assertIs(eval_bool(BoolOp("not", (truth,)), {"x": 0}), True)
        self.assertIs(eval_bool(BoolOp("and", (truth, BoolLit(True))), {"x": 1}), True)
        self.assertIs(eval_bool(BoolOp("or", (truth, BoolLit(False))), {"x": 0}), False)

    def test_evaluation_errors_for_missing_variables_and_bad_nodes(self):
        with self.assertRaisesRegex(DslError, "not available"):
            eval_int(Var("missing"), {})
        with self.assertRaisesRegex(DslError, "unsupported integer operator"):
            eval_int(BinOp("**", IntLit(2), IntLit(3)), {})
        with self.assertRaisesRegex(DslError, "not an integer expression"):
            eval_int(BoolLit(True), {})
        with self.assertRaisesRegex(DslError, "not a boolean expression"):
            eval_bool(IntLit(1), {})


class StaticValidationTests(unittest.TestCase):
    def test_well_formed_module_is_accepted(self):
        module = T1Module(
            id="grow",
            target="matter",
            condition=Compare("<", Var("matter"), IntLit(100)),
            operation="add",
            operand=BinOp("+", IntLit(1), IntLit(0)),
        )
        validate_module(module, Limits())

    def test_rule_cannot_read_another_variable(self):
        condition = Compare(">", Var("other"), IntLit(0))
        with self.assertRaisesRegex(DslError, "not visible to this rule"):
            validate_bool_expr(condition, allowed_vars={"matter"}, limits=Limits())
        module = T1Module(
            id="peek", target="matter", condition=condition, operation="add", operand=IntLit(1)
        )
        with self.assertRaisesRegex(DslError, "not visible to this rule"):
            validate_module(module, Limits())

    def test_operand_cannot_read_another_variable(self):
        module = T1Module(
            id="copy",
            target="matter",
            condition=BoolLit(True),
            operation="set",
            operand=Var("other"),
        )
        with self.assertRaisesRegex(DslError, "not visible to this rule"):
            validate_module(module, Limits())

    def test_type_mismatch_and_bad_operators_are_rejected(self):
        with self.assertRaisesRegex(DslError, "expected an integer expression"):
            validate_int_expr(BoolLit(True), allowed_vars={"x"}, limits=Limits())
        with self.assertRaisesRegex(DslError, "expected a boolean expression"):
            validate_bool_expr(IntLit(1), allowed_vars={"x"}, limits=Limits())
        with self.assertRaisesRegex(DslError, "unsupported binary operator"):
            validate_int_expr(
                BinOp("**", Var("x"), IntLit(2)), allowed_vars={"x"}, limits=Limits()
            )
        with self.assertRaisesRegex(DslError, "unsupported comparison"):
            validate_bool_expr(
                Compare("~=", Var("x"), IntLit(2)), allowed_vars={"x"}, limits=Limits()
            )
        with self.assertRaisesRegex(DslError, "exactly one argument"):
            validate_bool_expr(
                BoolOp("not", (BoolLit(True), BoolLit(False))),
                allowed_vars={"x"},
                limits=Limits(),
            )
        with self.assertRaisesRegex(DslError, "needs at least one argument"):
            validate_bool_expr(BoolOp("and", ()), allowed_vars={"x"}, limits=Limits())

    def test_unknown_operation_and_empty_id_are_rejected(self):
        bad_op = T1Module("m", "x", BoolLit(True), "delete", IntLit(1))
        with self.assertRaisesRegex(DslError, "operation must be"):
            validate_module(bad_op, Limits())
        bad_id = T1Module("  ", "x", BoolLit(True), "add", IntLit(1))
        with self.assertRaisesRegex(DslError, "module id"):
            validate_module(bad_id, Limits())

    def test_node_budget_counts_each_expression(self):
        expression = BinOp("+", IntLit(1), IntLit(2))  # three nodes
        validate_int_expr(expression, allowed_vars=set(), limits=Limits(max_expr_nodes=3))
        with self.assertRaisesRegex(DslError, "max_expr_nodes=2"):
            validate_int_expr(expression, allowed_vars=set(), limits=Limits(max_expr_nodes=2))

    def test_depth_budget_rejects_deep_trees(self):
        expression = Neg(Neg(Neg(IntLit(1))))  # root at depth 1, literal at depth 4
        validate_int_expr(expression, allowed_vars=set(), limits=Limits(max_expr_depth=4))
        with self.assertRaisesRegex(DslError, "max_expr_depth=3"):
            validate_int_expr(expression, allowed_vars=set(), limits=Limits(max_expr_depth=3))

    def test_invalid_static_limits(self):
        for keyword in ("max_rules_per_tick", "max_expr_nodes", "max_expr_depth"):
            with self.subTest(keyword=keyword):
                with self.assertRaises(DslError):
                    Limits(**{keyword: 0})


if __name__ == "__main__":
    unittest.main()
