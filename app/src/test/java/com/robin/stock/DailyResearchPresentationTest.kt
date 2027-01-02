package com.robin.stock

import org.junit.Assert.*
import org.junit.Test

class DailyResearchPresentationTest {
    @Test fun staleFallbackDoesNotReplaceNewerOrSameDayVisibleReport() {
        assertTrue(DailyResearchPresentation.keepDisplayedList("2026-12-31", "2026-12-30", true))
        assertTrue(DailyResearchPresentation.keepDisplayedList("2026-12-31", "2026-12-31", true))
        assertFalse(DailyResearchPresentation.keepDisplayedList("2026-12-31", "2026-12-31", false))
        assertFalse(DailyResearchPresentation.keepDisplayedList(null, "2026-12-31", true))
        assertFalse(DailyResearchPresentation.keepDisplayedList("2026-12-30", "2026-12-31", true))
    }

    @Test fun detailedReportRequiresExactPathIdentityAndNonemptyBody() {
        val id = "market-review-20261231-close-v1"
        val path = "/api/research/$id"
        assertEquals(path, DailyResearchPresentation.reportPath(id, path))
        assertNull(DailyResearchPresentation.reportPath(id, "/api/research/another-report"))
        assertNull(DailyResearchPresentation.reportPath("", "/api/research/"))
        assertTrue(DailyResearchPresentation.validReport(true, id, id, "完整正文"))
        assertFalse(DailyResearchPresentation.validReport(true, id, "another-report", "正文"))
        assertFalse(DailyResearchPresentation.validReport(true, id, id, "   "))
        assertFalse(DailyResearchPresentation.validReport(true, id, id, "null"))
        assertFalse(DailyResearchPresentation.validReport(false, id, id, "正文"))
    }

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
