package com.robin.stock

import java.time.LocalDate

/** Keep display availability separate from the research completion gate. */
object DailyResearchPresentation {
    private val reportIdPattern = Regex("[A-Za-z0-9][A-Za-z0-9._-]{0,199}")

    fun reportPath(id: String, path: String): String? =
        path.takeIf { reportIdPattern.matches(id) && it == "/api/research/$id" }

    fun validReport(ok: Boolean, requestedId: String, actualId: String, body: String): Boolean =
        ok && reportIdPattern.matches(requestedId) && requestedId == actualId &&
            body.isNotBlank() && body.trim() != "null"

    fun keepDisplayedList(displayedDate: String?, incomingDate: String, offline: Boolean): Boolean =
        offline && displayedDate != null && incomingDate <= displayedDate

    fun validList(ok: Boolean, date: String, hasItems: Boolean): Boolean =
        ok && hasItems && runCatching { LocalDate.parse(date).toString() == date }.getOrDefault(false)

    fun state(status: String, published: Boolean, completed: Boolean): String {
        val label = when (status) {
            "completed" -> if (published && completed) "已完整完成" else "待核验"
            "partial" -> "部分完成"
            "blocked" -> "待补证"
            "failed" -> "执行失败"
            "missing" -> "待补做"
            "waiting" -> "等待执行"
            else -> "待核验"
        }
        return if (published && !(status == "completed" && completed)) "$label · 有报告可读" else label
    }
}
