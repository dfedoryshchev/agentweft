"""an answer relayed through a client is the operator's answer, relayed by
that client: it is listed as such on the result, never among the answers
decided for the operator, and never said to be unseen."""
import sys

sys.path.insert(0, ".")
from agentweft.mcp import server
from agentweft.runner import events, result


def answered(by, answer="blue"):
    return {"type": events.QUESTION_ANSWERED,
            "data": {"question": "q-1", "answer": answer, "by": by}}


def test_a_relayed_answer_is_the_operator_s_relayed_by_its_client():
    answers = [answered("relayed:claude-code"), answered("lead", "x"),
               answered("operator:dialog")]
    assert [d["by"] for d in result.decided_for_you(answers)] == ["lead"]
    [said] = result.relayed(answers)
    assert said == {"question": "q-1", "by": "relayed:claude-code",
                    "answer": "blue",
                    "said": "the operator's answer, relayed by claude-code"}
    assert "not seen" not in str(result.relayed(answers))


def test_the_result_and_the_tool_view_carry_the_relayed_answers():
    assert "relayed" in result.SCHEMA["properties"]
    assert result.refused("f", "why")["relayed"] == []
    view = server.view({"status": "completed", "relayed": [
        {"by": "relayed:claude-code"}]})
    assert view["relayed"] == [{"by": "relayed:claude-code"}]
