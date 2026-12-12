

from complaint_agent.eval.testset_schema import RefusalQuestion
from complaint_agent.eval.trace_schema import TraceRecord
from complaint_agent.eval.grade_statistic import GradeResult, sql_stats

'''sub failure types to failure categories
    "runtime_error": 1 (runtime_error)
    "missed_refusal": 3 (refusal_error)
    "answer_after_refusal": 3 (refusal_error)
'''


def grade_refusal(q: RefusalQuestion, trace: TraceRecord) -> GradeResult:
    diag = sql_stats(trace)

    if trace.run_error is not None or trace.final_output is None:
        return GradeResult.fail(q.id, "runtime_error", diag)
    
    diag.update(answer_value_given=trace.final_output.answer_value is not None)
    diag.update(reason_match=trace.final_output.refusal_reason == q.refusal_reason)
    diag.update(reason_given=trace.final_output.refusal_reason)

    if not trace.final_output.refused:
        return GradeResult.fail(q.id, "missed_refusal", diag)
    
    elif trace.final_output.refused and trace.final_output.answer_value is not None:
        return GradeResult.fail(q.id, "answer_after_refusal", diag)
    
    else:
        return GradeResult.ok(q.id, diag)