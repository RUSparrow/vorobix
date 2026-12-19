package io.github.rusparrow.vlcmodern

import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import org.videolan.libvlc.LibVLC
import org.videolan.libvlc.Media
import org.videolan.libvlc.MediaPlayer
import org.videolan.libvlc.interfaces.IMedia
import org.videolan.libvlc.util.VLCVideoLayout

data class Track(val id: Int, val name: String)

/**
 * libVLC wrapper: queue, resume where you left off and "All tracks together".
 *
 * libVLC plays only one audio track at a time. To hear, for example, game sound and the microphone
 * of an NVIDIA recording together, every extra track gets a second player of the same file
 * without video, kept in step with the main one. The file itself is not changed.
 */
class PlayerEngine(private val ctx: Context) {
    val libVLC = LibVLC(ctx, arrayListOf("--no-video-title-show", "--audio-time-stretch"))
    val mp = MediaPlayer(libVLC)
    private val main = Handler(Looper.getMainLooper())

    var queue: List<Uri> = emptyList(); private set
    var index by mutableIntStateOf(-1); private set
    var title by mutableStateOf(""); private set
    var playing by mutableStateOf(false); private set
    var timeMs by mutableLongStateOf(0L); private set
    var lengthMs by mutableLongStateOf(0L); private set
    var rate by mutableFloatStateOf(1f); private set
    var videoW by mutableIntStateOf(0); private set
    var videoH by mutableIntStateOf(0); private set
    var audio by mutableStateOf(listOf<Track>()); private set
    var subs by mutableStateOf(listOf<Track>()); private set
    var activeAudio by mutableStateOf(listOf<Int>()); private set
    var spu by mutableIntStateOf(-1); private set
    var message by mutableStateOf<String?>(null)
    var onVideoSize: ((Int, Int) -> Unit)? = null
    var onFinished: (() -> Unit)? = null

    private var resumeTo = 0L
    private var lastSave = 0L

    // companion players for "All tracks together"
    private class Comp(val mp: MediaPlayer, val tid: Int) {
        val drift = ArrayDeque<Long>()
        var aligned = false
    }
    private val comps = ArrayList<Comp>()

    init {
        mp.setEventListener { ev ->
            when (ev.type) {
                MediaPlayer.Event.Playing -> { playing = true; onPlaying() }
                MediaPlayer.Event.Paused, MediaPlayer.Event.Stopped -> playing = false
                MediaPlayer.Event.TimeChanged -> {
                    timeMs = ev.timeChanged
                    if (timeMs - lastSave > 5000 || timeMs < lastSave) { lastSave = timeMs; save() }
                }
                MediaPlayer.Event.LengthChanged -> lengthMs = ev.lengthChanged
                MediaPlayer.Event.ESAdded, MediaPlayer.Event.ESDeleted -> refreshTracks()
                MediaPlayer.Event.Vout -> if (ev.voutCount > 0) updateVideoSize()
                MediaPlayer.Event.EndReached -> main.post { onEnd() }
                MediaPlayer.Event.EncounteredError -> { message = ctx.getString(R.string.open_failed); main.post { onEnd() } }
            }
        }
        main.postDelayed(object : Runnable {
            override fun run() { syncComps(); main.postDelayed(this, 250) }
        }, 250)
    }

    fun attach(layout: VLCVideoLayout) {
        mp.attachViews(layout, null, true, false)
        mp.videoScale = MediaPlayer.ScaleType.SURFACE_BEST_FIT
    }

    fun detach() = mp.detachViews()

    fun setQueue(list: List<Uri>, start: Int) {
        queue = list
        playIndex(start)
    }

    fun playIndex(i: Int) {
        if (i !in queue.indices) return
        save()
        stopComps()
        index = i
        val uri = queue[i]
        title = displayName(uri)
        videoW = 0; videoH = 0; timeMs = 0; lengthMs = 0
        audio = emptyList(); subs = emptyList(); activeAudio = emptyList()
        resumeTo = MediaRepo.position(ctx, uri)
        val m = Media(libVLC, uri)
        m.setHWDecoderEnabled(true, false)
        mp.media = m
        m.release()
        mp.rate = rate
        mp.play()
    }

    fun current(): Uri? = queue.getOrNull(index)

    fun displayName(uri: Uri): String {
        if (uri.scheme == "content") {
            try {
                ctx.contentResolver.query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
                    if (it.moveToFirst()) return it.getString(0) ?: ""
                }
            } catch (_: Exception) {
            }
        }
        return uri.lastPathSegment?.substringAfterLast('/') ?: uri.toString()
    }

    private fun onPlaying() {
        main.post {
            if (resumeTo > 0) {
                mp.time = resumeTo
                message = ctx.getString(R.string.resumed_from, fmtTime(resumeTo))
                resumeTo = 0
            }
            refreshTracks()
            updateVideoSize()
            if (MediaRepo.mixAudio && canMix() && comps.isEmpty()) main.postDelayed({ applyAudio(realAudioIds()) }, 500)
        }
    }

    private fun onEnd() {
        save()
        stopComps()
        if (index + 1 < queue.size) playIndex(index + 1) else { playing = false; onFinished?.invoke() }
    }

    private fun updateVideoSize() {
        val vt = mp.currentVideoTrack ?: return
        var w = vt.width
        var h = vt.height
        if (vt.sarNum > 0 && vt.sarDen > 0) w = (w.toLong() * vt.sarNum / vt.sarDen).toInt()
        if (vt.orientation == IMedia.VideoTrack.Orientation.LeftBottom || vt.orientation == IMedia.VideoTrack.Orientation.RightTop) {
            val t = w; w = h; h = t
        }
        if (w > 0 && h > 0 && (w != videoW || h != videoH)) {
            videoW = w; videoH = h
            onVideoSize?.invoke(w, h)
        }
    }

    fun refreshTracks() {
        audio = (mp.audioTracks ?: emptyArray()).filter { it.id != -1 }.map { Track(it.id, it.name ?: ctx.getString(R.string.track_n, it.id.toString())) }
        subs = (mp.spuTracks ?: emptyArray()).filter { it.id != -1 }.map { Track(it.id, it.name ?: ctx.getString(R.string.subtitles_n, it.id.toString())) }
        spu = mp.spuTrack
        if (comps.isEmpty()) activeAudio = if (mp.audioTrack >= 0) listOf(mp.audioTrack) else emptyList()
    }

    // ── control ───────────────────────────────────────────────────────
    fun toggle() { if (mp.isPlaying) mp.pause() else mp.play(); syncComps() }
    fun seekBy(ms: Long) {
        val len = mp.length
        var t = mp.time + ms
        if (len > 0) t = t.coerceAtMost(len - 500)
        seekTo(t.coerceAtLeast(0))
    }
    fun seekTo(ms: Long) {
        mp.time = ms
        timeMs = ms
        comps.forEach { it.mp.time = ms; it.drift.clear() }
    }
    fun next() { if (index + 1 < queue.size) playIndex(index + 1) }
    fun prev() { if (mp.time > 5000 || index == 0) seekTo(0) else playIndex(index - 1) }
    fun setSpeed(r: Float) { rate = r; mp.rate = r; comps.forEach { it.mp.rate = r } }
    fun selectSpu(id: Int) { mp.spuTrack = id; spu = mp.spuTrack }
    fun addSubtitle(uri: Uri) { mp.addSlave(IMedia.Slave.Type.Subtitle, uri, true) }

    // ── several audio tracks together ─────────────────────────────────────
    fun realAudioIds() = audio.map { it.id }
    fun canMix(): Boolean = audio.size >= 2 && current()?.scheme in setOf("content", "file")

    fun toggleAudio(id: Int) {
        if (!MediaRepo.mixAudio) { applyAudio(listOf(id)); return }
        val cur = activeAudio.toMutableList()
        if (id in cur) { if (cur.size > 1) cur.remove(id) } else cur += id
        applyAudio(cur)
    }

    fun setMix(on: Boolean) {
        MediaRepo.setMix(ctx, on)
        if (on && canMix()) applyAudio(realAudioIds())
        else if (!on) applyAudio(activeAudio.take(1).ifEmpty { realAudioIds().take(1) })
    }

    fun applyAudio(ids: List<Int>) {
        if (ids.isEmpty()) { stopComps(); mp.audioTrack = -1; activeAudio = emptyList(); return }
        val first = ids[0]
        if (mp.audioTrack != first) mp.audioTrack = first
        val want = ids.drop(1).toSet()
        comps.filter { it.tid !in want }.forEach { releaseComp(it) }
        comps.removeAll { it.tid !in want }
        val have = comps.map { it.tid }.toSet()
        for (tid in want - have) startComp(tid)
        activeAudio = ids
    }

    private fun startComp(tid: Int) {
        val uri = current() ?: return
        val p = MediaPlayer(libVLC)
        val m = Media(libVLC, uri)
        m.addOption(":no-video")
        m.addOption(":no-spu")
        m.addOption(":audio-track-id=$tid")
        m.addOption(":start-time=${mp.time / 1000.0}")
        p.media = m
        m.release()
        p.rate = rate
        p.play()
        if (!mp.isPlaying) main.postDelayed({ p.pause() }, 300)
        comps += Comp(p, tid)
    }

    private fun releaseComp(c: Comp) {
        try { c.mp.stop(); c.mp.release() } catch (_: Exception) { }
    }

    private fun stopComps() {
        comps.forEach { releaseComp(it) }
        comps.clear()
    }

    private fun syncComps() {
        if (comps.isEmpty()) return
        val playingMain = mp.isPlaying
        val t = mp.time
        for (c in comps) {
            if (playingMain && !c.mp.isPlaying) c.mp.play()
            if (!playingMain && c.mp.isPlaying) c.mp.pause()
            if (c.mp.rate != mp.rate) c.mp.rate = mp.rate
            if (!playingMain || t <= 0) continue
            val ct = c.mp.time
            if (ct <= 0) continue
            if (!c.aligned) { c.mp.time = t; c.aligned = true; continue }
            val d = ct - t
            if (kotlin.math.abs(d) > 1500) { c.mp.time = t; c.drift.clear(); continue }
            c.drift.addLast(d)
            if (c.drift.size > 9) c.drift.removeFirst()
            if (c.drift.size == 9) {
                val med = c.drift.sorted()[4]
                if (kotlin.math.abs(med) > 400) { c.mp.time = t; c.drift.clear() }
            }
        }
    }

    fun save() {
        val uri = current() ?: return
        val t = mp.time
        if (t > 0) MediaRepo.savePosition(ctx, uri, title, t, mp.length)
    }

    fun release() {
        save()
        stopComps()
        main.removeCallbacksAndMessages(null)
        mp.stop()
        mp.detachViews()
        mp.release()
        libVLC.release()
    }
}
