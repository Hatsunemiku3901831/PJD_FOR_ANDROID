package dev.pjdfa.game.manager

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import dev.pjdfa.game.R

// 文件选择器与分享统一在磁盘队列上查显示名。确认前不打开输入流。
@Suppress("DEPRECATION")
internal fun Context.importSources(intent: Intent, folder: Boolean = false): List<ImportSource> {
    val uris = linkedSetOf<Uri>()
    when (val extra = intent.extras?.get(Intent.EXTRA_STREAM)) {
        is Uri -> uris.add(extra)
        is List<*> -> uris.addAll(extra.filterIsInstance<Uri>())
    }
    intent.clipData?.let { clip ->
        for (index in 0 until clip.itemCount) clip.getItemAt(index).uri?.let { uris.add(it) }
    }
    intent.data?.let { uris.add(it) }
    return uris.mapNotNull { uri ->
        if (uri.scheme != "content" || uri.authority.isNullOrBlank()) return@mapNotNull null
        val doc = if (folder) {
            if (!DocumentsContract.isTreeUri(uri)) return@mapNotNull null
            DocumentsContract.buildDocumentUriUsingTree(uri, DocumentsContract.getTreeDocumentId(uri))
        } else uri
        val displayName = try {
            contentResolver.query(doc, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                ?.use { if (it.moveToFirst()) it.getString(0) else null }
        } catch (_: SecurityException) {
            null
        } catch (_: IllegalArgumentException) {
            null
        }
        ImportSource(uri.toString(), displayName ?: uri.lastPathSegment ?: getString(R.string.manager_file), folder)
    }
}
