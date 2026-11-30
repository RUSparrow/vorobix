package io.github.rusparrow.vlcmodern

import android.content.ContentUris
import android.content.Context
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.provider.MediaStore
import android.util.LruCache
import android.util.Size
import org.json.JSONArray
import org.json.JSONObject

data class VideoItem(
    val id: Long,
    val uri: Uri,
    val name: String,
    val folder: String,
    val durationMs: Long,
    val width: Int,
    val height: Int,
    val sizeBytes: Long,
    val dateModified: Long,
)

/** Видео на телефоне (MediaStore) и история просмотра: позиции и «Продолжить просмотр». */
object MediaRepo {
    fun videos(ctx: Context): List<VideoItem> {
        val out = ArrayList<VideoItem>()
        val coll = if (Build.VERSION.SDK_INT >= 29) MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL)
        else MediaStore.Video.Media.EXTERNAL_CONTENT_URI
        val proj = arrayOf(
            MediaStore.Video.Media._ID, MediaStore.Video.Media.DISPLAY_NAME, MediaStore.Video.Media.BUCKET_DISPLAY_NAME,
            MediaStore.Video.Media.DURATION, MediaStore.Video.Media.WIDTH, MediaStore.Video.Media.HEIGHT,
            MediaStore.Video.Media.SIZE, MediaStore.Video.Media.DATE_MODIFIED,
        )
        try {
            ctx.contentResolver.query(coll, proj, null, null, "${MediaStore.Video.Media.DATE_MODIFIED} DESC")?.use { c ->
                while (c.moveToNext()) {
                    val id = c.getLong(0)
                    out += VideoItem(
                        id = id,
                        uri = ContentUris.withAppendedId(coll, id),
                        name = c.getString(1) ?: "",
                        folder = c.getString(2) ?: "",
                        durationMs = c.getLong(3),
                        width = c.getInt(4),
                        height = c.getInt(5),
                        sizeBytes = c.getLong(6),
                        dateModified = c.getLong(7),
                    )
                }
            }
        } catch (_: SecurityException) {
        }
        return out
    }

    private val thumbs = object : LruCache<Long, Bitmap>(24 * 1024 * 1024) {
        override fun sizeOf(key: Long, value: Bitmap) = value.byteCount
    }

    fun thumbnail(ctx: Context, v: VideoItem): Bitmap? {
        thumbs.get(v.id)?.let { return it }
        val bmp = try {
            if (Build.VERSION.SDK_INT >= 29) ctx.contentResolver.loadThumbnail(v.uri, Size(480, 270), null)
            else @Suppress("DEPRECATION") MediaStore.Video.Thumbnails.getThumbnail(
                ctx.contentResolver, v.id, MediaStore.Video.Thumbnails.MINI_KIND, null)
        } catch (_: Exception) {
            null
        }
        if (bmp != null) thumbs.put(v.id, bmp)
        return bmp
    }

    // ── история ─────────────────────────────────────────────────────────────
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("history", Context.MODE_PRIVATE)

    fun position(ctx: Context, uri: Uri): Long = prefs(ctx).getLong("pos:$uri", 0L)

    fun savePosition(ctx: Context, uri: Uri, title: String, posMs: Long, lengthMs: Long) {
        val done = lengthMs > 0 && posMs > lengthMs - 15_000
        val p = prefs(ctx).edit()
        if (done || posMs < 5_000) p.remove("pos:$uri") else p.putLong("pos:$uri", posMs)
        // «Продолжить просмотр»: последние 12 файлов
        val arr = JSONArray(prefs(ctx).getString("recent", "[]"))
        val list = ArrayList<JSONObject>()
        for (i in 0 until arr.length()) {
            val o = arr.getJSONObject(i)
            if (o.getString("uri") != uri.toString()) list += o
        }
        list.add(0, JSONObject().put("uri", uri.toString()).put("title", title)
            .put("pos", posMs).put("len", lengthMs).put("done", done))
        p.putString("recent", JSONArray(list.take(12)).toString())
        p.apply()
    }

    data class Recent(val uri: Uri, val title: String, val pos: Long, val len: Long)

    fun recent(ctx: Context): List<Recent> {
        val arr = JSONArray(prefs(ctx).getString("recent", "[]"))
        val out = ArrayList<Recent>()
        for (i in 0 until arr.length()) {
            val o = arr.getJSONObject(i)
            if (o.optBoolean("done")) continue
            out += Recent(Uri.parse(o.getString("uri")), o.optString("title"), o.optLong("pos"), o.optLong("len"))
        }
        return out
    }

    fun forget(ctx: Context, uri: Uri) {
        val arr = JSONArray(prefs(ctx).getString("recent", "[]"))
        val keep = JSONArray()
        for (i in 0 until arr.length()) if (arr.getJSONObject(i).getString("uri") != uri.toString()) keep.put(arr.getJSONObject(i))
        prefs(ctx).edit().putString("recent", keep.toString()).remove("pos:$uri").apply()
    }

    var mixAudio: Boolean = false
    fun loadSettings(ctx: Context) {
        mixAudio = ctx.getSharedPreferences("settings", Context.MODE_PRIVATE).getBoolean("mix_audio", false)
    }

    fun setMix(ctx: Context, on: Boolean) {
        mixAudio = on
        ctx.getSharedPreferences("settings", Context.MODE_PRIVATE).edit().putBoolean("mix_audio", on).apply()
    }
}
