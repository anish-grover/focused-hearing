package app.focusedhearing.glasses

import java.net.URI

/** What `focused-hearing --phone` prints: https://computer:port/?key=...#cert=fingerprint */
data class Address(val host: String, val port: Int, val key: String, val fingerprint: String) {
    val page get() = "https://$host:$port/?key=$key"
    val eyes get() = "wss://$host:$port/api/eyes"

    companion object {
        fun read(text: String): Address? = runCatching {
            val u = URI(text.trim())
            val key = u.rawQuery.split("&").first { it.startsWith("key=") }.removePrefix("key=")
            val mark = u.rawFragment.split("&").first { it.startsWith("cert=") }.removePrefix("cert=").lowercase()
            require(u.scheme == "https" && u.host != null && Regex("[0-9a-f]{64}").matches(mark))
            require(Regex("[A-Za-z0-9_-]{16,}").matches(key))
            Address(u.host, if (u.port > 0) u.port else 443, key, mark)
        }.getOrNull()
    }
}
