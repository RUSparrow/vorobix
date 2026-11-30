package io.github.rusparrow.vlcmodern

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

// Палитра — та же, что у VLC Modern на компьютере (theme.py)
object C {
    val Bg = Color(0xFF0E0E0E)
    val Surface = Color(0xFF151515)
    val Panel = Color(0xFF1A1A1A)
    val Elev = Color(0xFF222222)
    val Border = Color(0xFF2A2A2A)
    val Text = Color(0xFFE8E8E8)
    val Text2 = Color(0xFFC4C4C4)
    val Muted = Color(0xFF8A8A8A)
    val Accent = Color(0xFFFF8800)
    val AccentHi = Color(0xFFFFA133)
    val OnAccent = Color(0xFF151515)
}

@Composable
fun VlcModernTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = C.Accent, onPrimary = C.OnAccent, secondary = C.Accent,
            background = C.Bg, onBackground = C.Text, surface = C.Panel, onSurface = C.Text,
            surfaceVariant = C.Elev, onSurfaceVariant = C.Text2, outline = C.Border,
        ),
        content = content,
    )
}

fun fmtTime(ms: Long): String {
    val s = (if (ms < 0) 0 else ms) / 1000
    val h = s / 3600
    val m = s % 3600 / 60
    val sec = s % 60
    return if (h > 0) "%d:%02d:%02d".format(h, m, sec) else "%d:%02d".format(m, sec)
}
