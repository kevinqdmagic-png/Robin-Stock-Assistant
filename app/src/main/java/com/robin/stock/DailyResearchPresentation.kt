package com.robin.stock

import java.time.LocalDate

/** Keep display availability separate from the research completion gate. */
object DailyResearchPresentation {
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
