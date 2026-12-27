package app.focusedhearing.glasses

import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString.Companion.toByteString

fun fingerprint(c: X509Certificate): String =
    MessageDigest.getInstance("SHA-256").digest(c.encoded).joinToString("") { "%02x".format(it) }

/** Sends glasses pictures to the computer. It talks only to the one certificate printed on that computer's screen. */
class Computer(private val address: Address, private val say: (String) -> Unit) : WebSocketListener() {
    private val only = object : X509TrustManager {
        override fun checkServerTrusted(chain: Array<X509Certificate>, type: String) {
            if (chain.isEmpty() || fingerprint(chain[0]) != address.fingerprint) throw CertificateException("Not your computer")
        }
        override fun checkClientTrusted(chain: Array<X509Certificate>, type: String) = throw CertificateException()
        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }
    private val client = OkHttpClient.Builder()
        .sslSocketFactory(SSLContext.getInstance("TLS").apply { init(null, arrayOf(only), null) }.socketFactory, only)
        .hostnameVerifier { _, _ -> true }                       // the exact certificate is checked above, which is stricter
        .pingInterval(10, TimeUnit.SECONDS)
        .build()

    @Volatile private var socket: WebSocket? = null
    @Volatile private var wanted = false

    fun open() {
        wanted = true
        connect()
    }

    private fun connect() {
        socket = client.newWebSocket(Request.Builder().url(address.eyes).header("X-Key", address.key).build(), this)
    }

    /** takenNs: when the picture arrived from the glasses, on this phone's clock. */
    fun send(jpeg: ByteArray, takenNs: Long) {
        val s = socket ?: return
        if (s.queueSize() > 400_000) return                      // Wi-Fi is behind: a fresh picture beats an old one
        val b = ByteBuffer.allocate(9 + jpeg.size).order(ByteOrder.LITTLE_ENDIAN)
        b.put(1).putDouble(takenNs / 1e9).put(jpeg)
        s.send(b.array().toByteString())
    }

    fun close() {
        wanted = false
        socket?.close(1000, null)
        client.dispatcher.executorService.shutdown()
    }

    override fun onOpen(webSocket: WebSocket, response: Response) = say("Sending glasses pictures")

    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
        if (!wanted) return; System.getenv("FH_TRY")?.let { println(t) }
        say("Lost the computer. Trying again")
        Thread.sleep(1500)                                       // OkHttp calls this on its own thread
        if (wanted) connect()
    }
}
