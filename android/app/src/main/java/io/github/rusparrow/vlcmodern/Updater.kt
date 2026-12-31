package io.github.rusparrow.vlcmodern

import android.app.DownloadManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import android.os.Build
import android.os.Environment
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ArrowCircleDown
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * Quiet updates, like on the desktop (updater.py): the app looks at the latest GitHub release at most
 * every few hours. If it is newer, a small orange badge shows on the home screen. A tap opens
 * "A new version is out" with "Update" and "Later". Nothing is forced.
 *
 * "Update" downloads the APK with the system download manager and opens the system installer.
 * The release APK is signed with the same key, so it installs over this one and keeps the history.
 */
object Updater {
    const val REPO = "RUSparrow/vorobix"
    private const val API = "https://api.github.com/repos/$REPO/releases/latest"
    const val PAGE = "https://github.com/$REPO/releases/latest"
    private const val RECHECK_MS = 6 * 3600 * 1000L

    data class Release(val version: String, val notes: String, val apkUrl: String?, val page: String)

    fun currentVersion(ctx: Context): String =
        try { ctx.packageManager.getPackageInfo(ctx.packageName, 0).versionName ?: "0" } catch (_: Exception) { "0" }

    fun parse(v: String): List<Int> {
        val m = Regex("""^\s*[vV]?(\d+(?:\.\d+)*)""").find(v) ?: return emptyList()
        val parts = m.groupValues[1].split(".").map { it.toInt() }.toMutableList()
        while (parts.size > 1 && parts.last() == 0) parts.removeAt(parts.size - 1)
        return parts
    }

    fun isNewer(remote: String, local: String): Boolean {
        val r = parse(remote); val l = parse(local)
        if (r.isEmpty()) return false
        for (i in 0 until maxOf(r.size, l.size)) {
            val a = r.getOrElse(i) { 0 }; val b = l.getOrElse(i) { 0 }
            if (a != b) return a > b
        }
        return false
    }

    private fun prefs(ctx: Context) = ctx.getSharedPreferences("updates", Context.MODE_PRIVATE)

    /** The newer release, or null. Uses a cached answer when the last check was recent. Call off the main thread. */
    fun check(ctx: Context): Release? {
        val p = prefs(ctx)
        val local = currentVersion(ctx)
        val cached = p.getString("json", null)
        val fresh = System.currentTimeMillis() - p.getLong("checked_at", 0) < RECHECK_MS
        val json = if (fresh && cached != null) cached else try {
            val c = URL(API).openConnection() as HttpURLConnection
            c.connectTimeout = 10_000; c.readTimeout = 15_000
            c.setRequestProperty("Accept", "application/vnd.github+json")
            c.setRequestProperty("User-Agent", "Vorobix-Android/$local")
            try {
                if (c.responseCode != 200) return releaseFrom(cached, local)
                c.inputStream.bufferedReader().use { it.readText() }
            } finally { c.disconnect() }
        } catch (_: Exception) {
            return releaseFrom(cached, local)      // offline: quietly try again later
        }
        p.edit().putString("json", json).putLong("checked_at", System.currentTimeMillis()).apply()
        return releaseFrom(json, local)
    }

    /** True when GitHub answered not long ago and had nothing newer; false when that is not known. */
    fun isLatest(ctx: Context): Boolean {
        val p = prefs(ctx)
        val json = p.getString("json", null) ?: return false
        return System.currentTimeMillis() - p.getLong("checked_at", 0) < RECHECK_MS &&
            json.contains("tag_name") && releaseFrom(json, currentVersion(ctx)) == null
    }

    private fun releaseFrom(json: String?, local: String): Release? {
        if (json == null) return null
        return try {
            val o = JSONObject(json)
            val tag = o.optString("tag_name")
            if (o.optBoolean("draft") || o.optBoolean("prerelease") || !isNewer(tag, local)) return null
            val assets = o.optJSONArray("assets")
            var apk: String? = null
            if (assets != null) for (i in 0 until assets.length()) {
                val a = assets.getJSONObject(i)
                if (a.optString("name").endsWith(".apk", ignoreCase = true)) { apk = a.optString("browser_download_url"); break }
            }
            Release(tag.trimStart('v', 'V'), shortNotes(o.optString("body")), apk, o.optString("html_url", PAGE))
        } catch (_: Exception) { null }
    }

    /** A few plain lines of the release notes, in the user's script when notes are in English and Russian. */
    fun shortNotes(body: String, limit: Int = 4): String {
        val cyr = Regex("[а-яА-ЯёЁіїєґІЇЄҐ]")
        val wantCyr = java.util.Locale.getDefault().language in setOf("ru", "uk", "be", "bg", "sr", "kk", "mk")
        var lines = body.lines().map { it.trim() }.filter { it.isNotEmpty() && !it.startsWith("#") && !it.startsWith("|") && !it.startsWith("---") && !it.startsWith("```") }
        if (lines.any { cyr.containsMatchIn(it) } && lines.any { !cyr.containsMatchIn(it) && Regex("[A-Za-z]").containsMatchIn(it) })
            lines = lines.filter { cyr.containsMatchIn(it) == wantCyr }
        return lines.map {
            "• " + it.replace(Regex("""\[([^\]]+)\]\([^)]*\)"""), "$1").replace(Regex("[*_`]"), "").trimStart('-', '•', ' ')
        }.take(limit).joinToString("\n")
    }

    /** Downloads the APK with the system download manager; the installer opens when it is done. */
    fun download(ctx: Context, r: Release) {
        val url = r.apkUrl
        if (url == null) { openPage(ctx, r.page); return }
        val app = ctx.applicationContext
        val dm = app.getSystemService(DownloadManager::class.java)
        val name = "Vorobix-${r.version}.apk"
        app.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)?.resolve(name)?.delete()
        val id = dm.enqueue(DownloadManager.Request(Uri.parse(url))
            .setTitle("Vorobix ${r.version}")
            .setMimeType("application/vnd.android.package-archive")
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE)
            .setDestinationInExternalFilesDir(app, Environment.DIRECTORY_DOWNLOADS, name))
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context, i: Intent) {
                if (i.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1) != id) return
                app.unregisterReceiver(this)
                val uri = dm.getUriForDownloadedFile(id) ?: return openPage(app, r.page)
                val install = Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
                try { app.startActivity(install) } catch (_: Exception) { openPage(app, r.page) }
            }
        }
        ContextCompat.registerReceiver(app, receiver, IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE),
            ContextCompat.RECEIVER_EXPORTED)
    }

    fun openPage(ctx: Context, page: String = PAGE) {
        try {
            ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(page)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (_: Exception) { }
    }
}

/** "Vorobix 1.5.1 · latest version" under the title. The second part shows only when it is known to be true. */
@Composable
fun VersionLine(latest: Boolean) {
    val ctx = LocalContext.current
    val name = "Vorobix ${Updater.currentVersion(ctx)}"
    Text(if (latest) "$name · ${stringResource(R.string.latest_version)}" else name, color = C.Muted, fontSize = 13.sp)
}

/** The badge: nothing at all until there is a newer version. */
@Composable
fun UpdateBadge(onChecked: (latest: Boolean) -> Unit) {
    val ctx = LocalContext.current
    var release by remember { mutableStateOf<Updater.Release?>(null) }
    var open by remember { mutableStateOf(false) }
    var started by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        release = withContext(Dispatchers.IO) { Updater.check(ctx) }
        onChecked(release == null && Updater.isLatest(ctx))
    }
    val r = release ?: return

    Box {
        IconButton(onClick = { open = true }) {
            Icon(Icons.Outlined.ArrowCircleDown, stringResource(R.string.update_is_out, r.version), tint = C.Accent, modifier = Modifier.size(26.dp))
        }
        Box(Modifier.align(Alignment.TopEnd).offset((-8).dp, 8.dp).size(8.dp).background(C.AccentHi, CircleShape))
    }
    if (open) {
        AlertDialog(
            onDismissRequest = { open = false },
            containerColor = C.Panel,
            title = { Text(stringResource(R.string.update_is_out, r.version), color = C.Text, fontWeight = FontWeight.SemiBold) },
            text = {
                Column {
                    Text(if (started) stringResource(R.string.update_downloading)
                         else stringResource(R.string.update_you_have, Updater.currentVersion(ctx)), color = C.Text2)
                    if (r.notes.isNotBlank())
                        Text(r.notes, color = C.Muted, fontSize = 13.sp, modifier = Modifier.padding(top = 10.dp))
                }
            },
            confirmButton = {
                TextButton(enabled = !started, onClick = { started = true; Updater.download(ctx, r) }) {
                    Text(stringResource(R.string.update), color = if (started) C.Muted else C.Accent, fontWeight = FontWeight.SemiBold)
                }
            },
            dismissButton = { TextButton(onClick = { open = false }) { Text(stringResource(if (started) R.string.close else R.string.later), color = C.Text2) } },
        )
    }
}
