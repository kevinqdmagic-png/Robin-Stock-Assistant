package com.robin.stock

/** Keeps each top-level page's reading position without persisting it beyond the activity. */
class PageScrollMemory {
    private val positions = linkedMapOf<String, Int>()
    private var activeKey: String? = null

    fun rememberCurrent(scrollY: Int) {
        activeKey?.let { positions[it] = scrollY.coerceAtLeast(0) }
    }

    fun activate(key: String): Int {
        activeKey = key
        return positions[key] ?: 0
    }

    fun snapshot(): Map<String, Int> = positions.toMap()

    fun restore(values: Map<String, Int>) {
        positions.clear()
        values.forEach { (key, value) ->
            if (key.isNotBlank()) positions[key] = value.coerceAtLeast(0)
        }
    }
}
