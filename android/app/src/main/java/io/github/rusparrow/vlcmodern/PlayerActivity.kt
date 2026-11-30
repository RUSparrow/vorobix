package io.github.rusparrow.vlcmodern

import android.content.Context
import android.content.Intent
import android.content.pm.ActivityInfo
import android.net.Uri
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.AspectRatio
import androidx.compose.material.icons.filled.Forward30
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Replay10
import androidx.compose.material.icons.filled.ScreenRotation
import androidx.compose.material.icons.filled.SkipNext
import androidx.compose.material.icons.filled.SkipPrevious
import androidx.compose.material.icons.filled.Subtitles
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import kotlinx.coroutines.delay
import org.json.JSONArray
import org.json.JSONObject
import org.videolan.libvlc.MediaPlayer
import org.videolan.libvlc.util.VLCVideoLayout
import java.io.File

class PlayerActivity : ComponentActivity() {
    private lateinit var engine: PlayerEngine
    private var layout: VLCVideoLayout? = null
    private var attached = false
    private var autoRotate = true

    companion object {
        fun start(ctx: Context, queue: List<Uri>, index: Int) {
            ctx.startActivity(Intent(ctx, PlayerActivity::class.java).apply {
                data = queue[index]
                putStringArrayListExtra("queue", ArrayList(queue.map { it.toString() }))
                putExtra("index", index)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            })
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        MediaRepo.loadSettings(this)
        autoRotate = getSharedPreferences("settings", MODE_PRIVATE).getBoolean("auto_rotate", true)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowInsetsControllerCompat(window, window.decorView).apply {
            hide(WindowInsetsCompat.Type.systemBars())
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
        engine = PlayerEngine(this)
        // Экран — под форму видео: вертикальное смотрим стоя, широкое — лёжа (как окно на компьютере)
        engine.onVideoSize = { w, h ->
            if (autoRotate) requestedOrientation =
                if (h > w) ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT else ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        }
        engine.onFinished = { finish() }
        openIntent(intent)
        setContent { VlcModernTheme { PlayerScreen() } }
        if (intent.getBooleanExtra("selftest", false)) selftest()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        openIntent(intent)
    }

    private fun openIntent(i: Intent) {
        val data = i.data ?: return
        val q = i.getStringArrayListExtra("queue")?.map { Uri.parse(it) }
        if (q != null && q.isNotEmpty()) engine.setQueue(q, i.getIntExtra("index", 0).coerceIn(0, q.size - 1))
        else engine.setQueue(listOf(data), 0)
    }

    override fun onStart() {
        super.onStart()
        layout?.let { if (!attached) { engine.attach(it); attached = true } }
    }

    override fun onStop() {
        super.onStop()
        if (engine.mp.isPlaying) engine.toggle()
        engine.save()
        if (attached) { engine.detach(); attached = false }
    }

    override fun onDestroy() {
        super.onDestroy()
        engine.release()
    }

    private fun setAutoRotate(on: Boolean) {
        autoRotate = on
        getSharedPreferences("settings", MODE_PRIVATE).edit().putBoolean("auto_rotate", on).apply()
        if (on && engine.videoW > 0) engine.onVideoSize?.invoke(engine.videoW, engine.videoH)
        if (!on) requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_FULL_USER
    }

    /** Подзаголовки из «Файлов»: libVLC читает только обычные файлы, поэтому копируем во временную папку. */
    private fun addSubtitle(uri: Uri) {
        try {
            val name = engine.displayName(uri).ifBlank { "subs.srt" }
            val f = File(cacheDir, name)
            contentResolver.openInputStream(uri)?.use { inp -> f.outputStream().use { inp.copyTo(it) } }
            engine.addSubtitle(Uri.fromFile(f))
            engine.message = "Субтитры добавлены"
        } catch (e: Exception) {
            engine.message = "Не удалось открыть субтитры"
        }
    }

    // ── самопроверка (GitHub Actions, эмулятор) ───────────────────────────
    private fun selftest() {
        val h = android.os.Handler(mainLooper)
        h.postDelayed({
            val st = JSONObject()
            st.put("playing", engine.mp.isPlaying)
            st.put("time_ms", engine.mp.time)
            st.put("video", JSONArray(listOf(engine.videoW, engine.videoH)))
            st.put("orientation", requestedOrientation)
            st.put("audio_tracks", JSONArray(engine.audio.map { "${it.id}:${it.name}" }))
            st.put("vout", engine.mp.vlcVout.areViewsAttached())
            if (engine.canMix()) engine.setMix(true)
            h.postDelayed({
                st.put("mix_active", JSONArray(engine.activeAudio))
                st.put("time_ms_after", engine.mp.time)
                File(getExternalFilesDir(null), "selftest.json").writeText(st.toString(1))
            }, 3000)
        }, 8000)
    }

    // ── интерфейс ─────────────────────────────────────────────────────────
    @OptIn(ExperimentalMaterial3Api::class)
    @Composable
    private fun PlayerScreen() {
        val e = engine
        var controls by remember { mutableStateOf(true) }
        var touch by remember { mutableLongStateOf(0L) }
        var showTracks by remember { mutableStateOf(false) }
        var showSpeed by remember { mutableStateOf(false) }
        var scale by remember { mutableIntStateOf(0) }
        var dragging by remember { mutableStateOf(false) }
        var dragValue by remember { mutableFloatStateOf(0f) }
        var flash by remember { mutableStateOf<String?>(null) }

        LaunchedEffect(controls, touch, e.playing, showTracks) {
            if (controls && e.playing && !showTracks) { delay(3500); controls = false }
        }
        LaunchedEffect(e.message) {
            if (e.message != null) { flash = e.message; delay(2200); if (flash == e.message) flash = null; e.message = null }
        }
        val pickSub = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
            if (uri != null) addSubtitle(uri)
        }

        Box(
            Modifier.fillMaxSize().background(Color.Black)
                .pointerInput(Unit) {
                    detectTapGestures(
                        onTap = { controls = !controls; touch = System.currentTimeMillis() },
                        onDoubleTap = { off ->
                            val back = off.x < size.width / 2
                            e.seekBy(if (back) -10_000 else 10_000)
                            e.message = if (back) "« 10 с" else "10 с »"
                        },
                    )
                },
        ) {
            AndroidView(factory = { c ->
                VLCVideoLayout(c).also {
                    layout = it
                    e.attach(it); attached = true
                }
            }, modifier = Modifier.fillMaxSize())

            flash?.let {
                Text(it, color = C.Text, fontSize = 15.sp, fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.align(Alignment.TopEnd).statusBarsPadding().padding(20.dp)
                        .background(Color(0xD8121212), RoundedCornerShape(10.dp)).padding(horizontal = 16.dp, vertical = 9.dp))
            }

            AnimatedVisibility(controls, enter = fadeIn(), exit = fadeOut(), modifier = Modifier.fillMaxSize()) {
                Box(Modifier.fillMaxSize()) {
                    // затемнение сверху и снизу, чтобы кнопки читались на любом кадре
                    Box(Modifier.fillMaxWidth().height(120.dp).align(Alignment.TopCenter)
                        .background(Brush.verticalGradient(listOf(Color(0xB0000000), Color.Transparent))))
                    Box(Modifier.fillMaxWidth().height(170.dp).align(Alignment.BottomCenter)
                        .background(Brush.verticalGradient(listOf(Color.Transparent, Color(0xC8000000)))))

                    // шапка
                    Row(Modifier.fillMaxWidth().align(Alignment.TopCenter).statusBarsPadding().padding(6.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        IconButton(onClick = { finish() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Назад", tint = C.Text) }
                        Text(e.title, color = C.Text, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f))
                        IconButton(onClick = { showTracks = true }) { Icon(Icons.Filled.Subtitles, "Субтитры и аудио", tint = C.Text) }
                    }

                    // по центру — воспроизведение, как в «Медиаплеере» Windows
                    Row(Modifier.align(Alignment.Center), verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                        RoundIcon(Icons.Filled.SkipPrevious, "Предыдущий", 30) { e.prev(); touch = System.currentTimeMillis() }
                        RoundIcon(Icons.Filled.Replay10, "Назад на 10 секунд", 34) { e.seekBy(-10_000); touch = System.currentTimeMillis() }
                        Box(Modifier.size(72.dp).clip(CircleShape).background(C.Accent).clickable { e.toggle(); touch = System.currentTimeMillis() },
                            contentAlignment = Alignment.Center) {
                            Icon(if (e.playing) Icons.Filled.Pause else Icons.Filled.PlayArrow,
                                if (e.playing) "Пауза" else "Играть", tint = C.OnAccent, modifier = Modifier.size(40.dp))
                        }
                        RoundIcon(Icons.Filled.Forward30, "Вперёд на 30 секунд", 34) { e.seekBy(30_000); touch = System.currentTimeMillis() }
                        RoundIcon(Icons.Filled.SkipNext, "Следующий", 30) { e.next(); touch = System.currentTimeMillis() }
                    }

                    // низ: перемотка и кнопки
                    Column(Modifier.fillMaxWidth().align(Alignment.BottomCenter).navigationBarsPadding()
                        .padding(horizontal = 16.dp, vertical = 6.dp)) {
                        val len = e.lengthMs.coerceAtLeast(1)
                        val pos = if (dragging) dragValue else (e.timeMs.toFloat() / len).coerceIn(0f, 1f)
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(fmtTime(if (dragging) (dragValue * len).toLong() else e.timeMs), color = C.Text2, fontSize = 12.sp)
                            Slider(
                                value = pos,
                                onValueChange = { dragging = true; dragValue = it; touch = System.currentTimeMillis() },
                                onValueChangeFinished = { e.seekTo((dragValue * len).toLong()); dragging = false },
                                colors = SliderDefaults.colors(thumbColor = C.Accent, activeTrackColor = C.Accent,
                                    inactiveTrackColor = Color(0x55FFFFFF)),
                                // тонкая полоса и круглый бегунок, как на компьютере
                                thumb = { Box(Modifier.size(16.dp).background(C.Accent, CircleShape)) },
                                track = { st ->
                                    Box(Modifier.fillMaxWidth().height(4.dp).clip(RoundedCornerShape(2.dp))
                                        .background(Color(0x55FFFFFF))) {
                                        Box(Modifier.fillMaxWidth(st.value.coerceIn(0f, 1f)).height(4.dp).background(C.Accent))
                                    }
                                },
                                modifier = Modifier.weight(1f).padding(horizontal = 10.dp),
                            )
                            Text(if (e.lengthMs > 0) fmtTime(e.lengthMs) else "--:--", color = C.Text2, fontSize = 12.sp)
                        }
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            IconButton(onClick = { setAutoRotate(!autoRotate); e.message = if (autoRotate) "Поворот под видео" else "Поворот как у телефона" }) {
                                Icon(Icons.Filled.ScreenRotation, "Поворот", tint = if (autoRotate) C.Accent else C.Text)
                            }
                            IconButton(onClick = {
                                scale = (scale + 1) % 3
                                e.mp.videoScale = listOf(MediaPlayer.ScaleType.SURFACE_BEST_FIT, MediaPlayer.ScaleType.SURFACE_FILL,
                                    MediaPlayer.ScaleType.SURFACE_ORIGINAL)[scale]
                                e.message = listOf("Целиком", "Заполнить экран", "Исходный размер")[scale]
                            }) { Icon(Icons.Filled.AspectRatio, "Масштаб", tint = C.Text) }
                            Spacer(Modifier.weight(1f))
                            Box {
                                TextButton(onClick = { showSpeed = true }) {
                                    Text("${if (e.rate % 1f == 0f) e.rate.toInt().toString() else e.rate.toString()}×", color = C.Text)
                                }
                                DropdownMenu(showSpeed, onDismissRequest = { showSpeed = false }) {
                                    for (r in listOf(0.5f, 0.75f, 1f, 1.25f, 1.5f, 2f)) {
                                        DropdownMenuItem(text = { Text("$r×", color = if (r == e.rate) C.Accent else C.Text) },
                                            onClick = { e.setSpeed(r); showSpeed = false })
                                    }
                                }
                            }
                            IconButton(onClick = { showTracks = true }) { Icon(Icons.Filled.Subtitles, "Субтитры и аудио", tint = C.Text) }
                        }
                    }
                }
            }
        }

        if (showTracks) {
            ModalBottomSheet(onDismissRequest = { showTracks = false }, containerColor = C.Panel) {
                TracksSheet(onPickSub = { pickSub.launch(arrayOf("*/*")) })
            }
        }
    }

    @Composable
    private fun RoundIcon(icon: ImageVector, desc: String, size: Int, onClick: () -> Unit) {
        Box(Modifier.size((size + 22).dp).clip(CircleShape).clickable(onClick = onClick), contentAlignment = Alignment.Center) {
            Icon(icon, desc, tint = C.Text, modifier = Modifier.size(size.dp))
        }
    }

    /** Субтитры и аудио в одном меню — выбранный пункт с оранжевой полоской, как на компьютере. */
    @Composable
    private fun TracksSheet(onPickSub: () -> Unit) {
        val e = engine
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 12.dp).padding(bottom = 24.dp)) {
            Section("Субтитры")
            OptionRow("Выкл.", e.spu == -1 || e.subs.isEmpty()) { e.selectSpu(-1) }
            e.subs.forEach { t -> OptionRow(t.name, t.id == e.spu) { e.selectSpu(t.id) } }
            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).clickable(onClick = onPickSub).padding(12.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Filled.Add, null, tint = C.Accent, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(10.dp))
                Text("Выберите файл субтитров…", color = C.Text2)
            }
            HorizontalDivider(color = C.Border, modifier = Modifier.padding(vertical = 6.dp))
            Section("Аудио")
            if (e.audio.isEmpty()) Text("Нет дорожек", color = C.Muted, modifier = Modifier.padding(12.dp))
            e.audio.forEach { t -> OptionRow(t.name, t.id in e.activeAudio) { e.toggleAudio(t.id) } }
            if (e.canMix()) {
                Row(Modifier.fillMaxWidth().padding(start = 12.dp, end = 4.dp, top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Все дорожки вместе", color = C.Text)
                        Text("Например, звук игры и микрофон. Файл не меняется.", color = C.Muted, fontSize = 12.sp)
                    }
                    Switch(MediaRepo.mixAudio, onCheckedChange = { e.setMix(it) },
                        colors = SwitchDefaults.colors(checkedTrackColor = C.Accent, checkedThumbColor = C.OnAccent))
                }
            }
        }
    }

    @Composable
    private fun Section(text: String) {
        Text(text, color = C.Muted, fontSize = 12.sp, modifier = Modifier.padding(start = 12.dp, top = 10.dp, bottom = 4.dp))
    }

    @Composable
    private fun OptionRow(text: String, on: Boolean, onClick: () -> Unit) {
        Row(Modifier.fillMaxWidth().padding(vertical = 1.dp).clip(RoundedCornerShape(6.dp))
            .background(if (on) Color(0x12FFFFFF) else Color.Transparent).clickable(onClick = onClick).height(44.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.width(3.dp).height(20.dp).background(if (on) C.Accent else Color.Transparent, RoundedCornerShape(2.dp)))
            Text(text, color = if (on) C.Text else C.Text2, maxLines = 1, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(start = 12.dp, end = 12.dp))
        }
    }
}
