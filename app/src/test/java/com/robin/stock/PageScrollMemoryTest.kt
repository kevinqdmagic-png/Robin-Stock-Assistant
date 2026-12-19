package com.robin.stock

import org.junit.Assert.assertEquals
import org.junit.Test

class PageScrollMemoryTest {
    @Test fun keepsIndependentReadingPositionForEveryPage() {
        val memory = PageScrollMemory()

        assertEquals(0, memory.activate("research:daily"))
        memory.rememberCurrent(840)
        assertEquals(0, memory.activate("validation:performance"))
        memory.rememberCurrent(320)

        assertEquals(840, memory.activate("research:daily"))
        assertEquals(320, memory.activate("validation:performance"))
    }

    @Test fun snapshotRestoresAfterActivityRecreationAndRejectsNegativeOffsets() {
        val first = PageScrollMemory()
        first.activate("stock:600000")
        first.rememberCurrent(-20)
        first.activate("research:archive")
        first.rememberCurrent(1260)

        val restored = PageScrollMemory()
        restored.restore(first.snapshot())

        assertEquals(0, restored.activate("stock:600000"))
        assertEquals(1260, restored.activate("research:archive"))
    }
}
