package dev.groot.android

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.app.KeyguardManager

/** Android's hands belong to this phone. It never acts on requests from another device. */
class PhoneHandsService : AccessibilityService() {
    @Volatile private var active = false
    override fun onAccessibilityEvent(event: AccessibilityEvent?) { if (active && event?.eventType == AccessibilityEvent.TYPE_TOUCH_INTERACTION_START) active = false }
    override fun onInterrupt() { active = false }
    fun beginPhoneTask(): Boolean { if (getSystemService(KeyguardManager::class.java).isKeyguardLocked) return false; active = true; return true }
    fun stopPhoneTask() { active = false }
    fun currentScreenText(): String {
        if (!active || getSystemService(KeyguardManager::class.java).isKeyguardLocked) return ""
        return rootInActiveWindow?.let { root -> buildList { collect(root, this, 0) }.joinToString("\n").take(20000) } ?: ""
    }
    private fun collect(node: AccessibilityNodeInfo, out: MutableList<String>, depth: Int) {
        if (depth > 18 || out.size > 500) return
        if (node.isVisibleToUser) {
            val label = node.text?.toString()?.takeIf { it.isNotBlank() } ?: node.contentDescription?.toString()?.takeIf { it.isNotBlank() }
            if (label != null) out += label
            for (i in 0 until node.childCount) node.getChild(i)?.let { collect(it, out, depth + 1) }
        }
    }
    fun tap(x: Float, y: Float): Boolean {
        if (!active || rootInActiveWindow == null) return false
        val path = Path().apply { moveTo(x, y) }
        return dispatchGesture(GestureDescription.Builder().addStroke(GestureDescription.StrokeDescription(path, 0, 80)).build(), null, null)
    }
    fun typeFocused(text: String): Boolean {
        if (!active || getSystemService(KeyguardManager::class.java).isKeyguardLocked) return false
        val field = rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: return false
        if (!field.isEditable || field.isPassword) return false
        return field.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, android.os.Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text) })
    }
}
