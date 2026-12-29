package dev.pjdfa.game.manager

import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI

internal class DownloadError(message: String) : IOException(message)

// 正式请求和本机用例共用名单与跳转判断，替身只更换最后建立连接的动作。
internal class InstallHttp(
    private val connect: (URI) -> HttpURLConnection = { it.toURL().openConnection() as HttpURLConnection },
) {
    private val hosts = setOf(BANANA, "files.$BANANA", ARCHIVE, "pixeldrain.com")
    private val fileCache = Regex("filecache[0-9]+[.]${Regex.escape(BANANA)}")

    fun read(link: InstallLink): InstallPost = get(link.api, redirects = 0) { response ->
        if (response.responseCode != 200) throw DownloadError("${link.site} $NOT_AVAILABLE")
        val content = response.inputStream.bufferedReader().use { it.readText() }
        link.post(content)
    }

    fun <T> get(
        address: String, offset: Long = 0, validator: String? = null, redirects: Int = 5,
        read: (HttpURLConnection) -> T,
    ): T {
        var uri = URI.create(address)
        val fromBanana = uri.host == BANANA
        repeat(redirects + 1) {
            val host = uri.host?.lowercase()
            val allowed = host in hosts || (fromBanana && fileCache.matches(host.orEmpty()))
            if (uri.scheme != "https" || !allowed || uri.rawAuthority != uri.host) {
                throw DownloadError("下载地址不在允许范围内，已停止（${host ?: "未知域名"}）")
            }
            val connection = connect(uri)
            try {
                connection.instanceFollowRedirects = false
                connection.useCaches = false
                connection.connectTimeout = 15000
                connection.readTimeout = 20000
                connection.setRequestProperty("User-Agent", "PJD-Manager/1")
                connection.setRequestProperty("Accept-Encoding", "identity")
                if (offset > 0) {
                    connection.setRequestProperty("Range", "bytes=$offset-")
                    if (validator != null) connection.setRequestProperty("If-Range", validator)
                }
                when (connection.responseCode) {
                    301, 302, 303, 307, 308 -> {
                        val location = connection.getHeaderField("Location") ?: throw DownloadError(NOT_AVAILABLE)
                        uri = try { uri.resolve(location) }
                            catch (_: IllegalArgumentException) { throw DownloadError(NOT_AVAILABLE) }
                    }
                    else -> return read(connection)
                }
            } finally {
                connection.disconnect()
            }
        }
        throw DownloadError(if (redirects == 0) NOT_AVAILABLE else "网站跳转次数过多，已停止")
    }
}
