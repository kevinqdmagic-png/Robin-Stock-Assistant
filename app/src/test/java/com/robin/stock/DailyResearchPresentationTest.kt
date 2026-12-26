package com.robin.stock

import org.junit.Assert.*
import org.junit.Test

class DailyResearchPresentationTest {
    @Test fun malformedResponseDoesNotReplaceLastGoodList() {
        assertTrue(DailyResearchPresentation.validList(true, "2026-12-25", true))
        assertFalse(DailyResearchPresentation.validList(false, "2026-12-25", true))
        assertFalse(DailyResearchPresentation.validList(true, "2026-02-30", true))
        assertFalse(DailyResearchPresentation.validList(true, "2026-12-25", false))
    }

    @Test fun publishedPartialDoesNotBecomeComplete() {
        assertEquals("待补证 · 有报告可读", DailyResearchPresentation.state("blocked", true, false))
        assertEquals("部分完成 · 有报告可读", DailyResearchPresentation.state("partial", true, false))
        assertEquals("待核验", DailyResearchPresentation.state("completed", false, true))
        assertEquals("待核验 · 有报告可读", DailyResearchPresentation.state("completed", true, false))
        assertEquals("已完整完成", DailyResearchPresentation.state("completed", true, true))
    }
}
