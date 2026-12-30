package io.github.rusparrow.vlcmodern

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.FolderOpen
import androidx.compose.material.icons.filled.Movie
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class MainActivity : ComponentActivity() {
    private val mediaPerm = if (Build.VERSION.SDK_INT >= 33) Manifest.permission.READ_MEDIA_VIDEO
    else Manifest.permission.READ_EXTERNAL_STORAGE

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { VorobixTheme { Home() } }
    }

    private fun hasPerm() = ContextCompat.checkSelfPermission(this, mediaPerm) == PackageManager.PERMISSION_GRANTED

    @Composable
    private fun Home() {
        var granted by remember { mutableStateOf(hasPerm()) }
        var reload by remember { mutableIntStateOf(0) }
        val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted = it; reload++ }
        val open = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
            if (uri != null) {
                try { contentResolver.takePersistableUriPermission(uri, android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION) } catch (_: Exception) { }
                PlayerActivity.start(this, listOf(uri), 0)
            }
        }
        LaunchedEffect(Unit) { if (!granted) ask.launch(mediaPerm) }
        // after returning from the player, refresh "Continue watching"
        val owner = LocalLifecycleOwner.current
        LaunchedEffect(owner) { owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) { reload++ } }

        val videos by produceState(emptyList<VideoItem>(), granted, reload) {
            value = if (granted) withContext(Dispatchers.IO) { MediaRepo.videos(this@MainActivity) } else emptyList()
        }
        val recent = remember(reload) { MediaRepo.recent(this) }
        var folder by remember { mutableStateOf<String?>(null) }
        var latest by remember { mutableStateOf(false) }
        val folders = remember(videos) { videos.groupingBy { it.folder }.eachCount().entries.sortedByDescending { it.value }.map { it.key } }
        val shown = if (folder == null) videos else videos.filter { it.folder == folder }

        LazyColumn(Modifier.fillMaxSize().background(C.Bg).safeDrawingPadding(), contentPadding = PaddingValues(bottom = 24.dp)) {
            item {
                Row(Modifier.padding(start = 20.dp, end = 20.dp, top = 22.dp), verticalAlignment = Alignment.CenterVertically) {
                    Image(painterResource(R.drawable.ic_vorobix), null, Modifier.size(56.dp))
                    Spacer(Modifier.width(8.dp))
                    Column {
                        Text(getString(R.string.what_to_watch), color = C.Text, fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
                        VersionLine(latest)
                    }
                    Spacer(Modifier.weight(1f))
                    UpdateBadge { latest = it }
                }
                Button(onClick = { open.launch(arrayOf("video/*", "audio/*")) },
                    colors = ButtonDefaults.buttonColors(containerColor = C.Accent, contentColor = C.OnAccent),
                    shape = RoundedCornerShape(8.dp), modifier = Modifier.padding(start = 20.dp, top = 16.dp)) {
                    Icon(Icons.Filled.FolderOpen, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(8.dp))
                    Text(getString(R.string.open_file), fontWeight = FontWeight.SemiBold)
                }
            }
            if (recent.isNotEmpty()) {
                item { Header(getString(R.string.continue_watching)) }
                item {
                    LazyRow(contentPadding = PaddingValues(horizontal = 20.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        items(recent) { r ->
                            val v = videos.firstOrNull { it.uri == r.uri }
                            Column(Modifier.width(210.dp).clickable { PlayerActivity.start(this@MainActivity, listOf(r.uri), 0) }) {
                                Thumb(v, Modifier.fillMaxWidth().aspectRatio(16f / 9f), progress = if (r.len > 0) r.pos.toFloat() / r.len else 0f)
                                Text(r.title, color = C.Text2, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.padding(top = 6.dp))
                                Text(getString(R.string.pos_of_len, fmtTime(r.pos), fmtTime(r.len)), color = C.Muted, fontSize = 11.sp)
                            }
                        }
                    }
                }
            }
            item { Header(getString(R.string.video)) }
            if (!granted) {
                item {
                    Column(Modifier.padding(horizontal = 20.dp)) {
                        Text(getString(R.string.allow_video_access), color = C.Text2)
                        Button(onClick = { ask.launch(mediaPerm) }, colors = ButtonDefaults.buttonColors(containerColor = C.Elev, contentColor = C.Text),
                            modifier = Modifier.padding(top = 10.dp)) { Text(getString(R.string.allow)) }
                    }
                }
            } else if (videos.isEmpty()) {
                item { Text(getString(R.string.no_videos), color = C.Muted, modifier = Modifier.padding(horizontal = 20.dp)) }
            } else {
                item {
                    LazyRow(contentPadding = PaddingValues(horizontal = 20.dp), horizontalArrangement = Arrangement.spacedBy(8.dp),
                        modifier = Modifier.padding(bottom = 10.dp)) {
                        item { Chip(getString(R.string.all), folder == null) { folder = null } }
                        items(folders) { f -> Chip(f.ifBlank { getString(R.string.no_folder) }, folder == f) { folder = f } }
                    }
                }
                items(shown, key = { it.id }) { v ->
                    Row(Modifier.fillMaxWidth().clickable {
                        // queue: the other videos of the same folder, in order, like episodes
                        val same = videos.filter { it.folder == v.folder }.sortedBy { it.name.lowercase() }
                        PlayerActivity.start(this@MainActivity, same.map { it.uri }, same.indexOf(v).coerceAtLeast(0))
                    }.padding(horizontal = 20.dp, vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                        val pos = remember(reload) { MediaRepo.position(this@MainActivity, v.uri) }
                        Thumb(v, Modifier.width(128.dp).aspectRatio(16f / 9f), if (v.durationMs > 0) pos.toFloat() / v.durationMs else 0f)
                        Column(Modifier.padding(start = 12.dp).weight(1f)) {
                            Text(v.name, color = C.Text, fontSize = 14.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                            Text(listOfNotNull(fmtTime(v.durationMs), v.folder.ifBlank { null },
                                if (v.height > v.width) getString(R.string.vertical) else null).joinToString(" · "),
                                color = C.Muted, fontSize = 12.sp, modifier = Modifier.padding(top = 2.dp))
                        }
                    }
                }
            }
        }
    }

    @Composable
    private fun Header(text: String) {
        Text(text, color = C.Text, fontSize = 17.sp, fontWeight = FontWeight.SemiBold,
            modifier = Modifier.padding(start = 20.dp, top = 26.dp, bottom = 12.dp))
    }

    @Composable
    private fun Chip(text: String, on: Boolean, onClick: () -> Unit) {
        Text(text, color = if (on) C.OnAccent else C.Text2, fontSize = 13.sp,
            fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal,
            modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(if (on) C.Accent else C.Elev)
                .border(1.dp, if (on) C.Accent else C.Border, RoundedCornerShape(8.dp))
                .clickable(onClick = onClick).padding(horizontal = 12.dp, vertical = 6.dp))
    }

    @Composable
    private fun Thumb(v: VideoItem?, modifier: Modifier, progress: Float) {
        val ctx = LocalContext.current
        val bmp by produceState<Bitmap?>(null, v?.id) {
            value = if (v == null) null else withContext(Dispatchers.IO) { MediaRepo.thumbnail(ctx, v) }
        }
        Box(modifier.clip(RoundedCornerShape(6.dp)).background(Color(0xFF232323)), contentAlignment = Alignment.Center) {
            val b = bmp
            if (b != null) Image(b.asImageBitmap(), null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
            else Icon(Icons.Filled.Movie, null, tint = Color(0xFF6E6E6E))
            if (progress > 0.01f) {
                Box(Modifier.align(Alignment.BottomStart).fillMaxWidth().height(3.dp).background(Color(0xA0000000)))
                Box(Modifier.align(Alignment.BottomStart).fillMaxWidth(progress.coerceIn(0f, 1f)).height(3.dp).background(C.Accent))
            }
        }
    }
}

@Suppress("unused")
private fun Uri.isLocal() = scheme == "content" || scheme == "file"
