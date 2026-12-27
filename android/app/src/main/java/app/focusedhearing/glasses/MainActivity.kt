package app.focusedhearing.glasses

import android.Manifest.permission.BLUETOOTH_CONNECT
import android.Manifest.permission.RECORD_AUDIO
import android.annotation.SuppressLint
import android.content.pm.PackageManager.PERMISSION_GRANTED
import android.net.http.SslError
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.view.WindowManager
import android.webkit.PermissionRequest
import android.webkit.SslErrorHandler
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions
import androidx.lifecycle.lifecycleScope
import com.meta.wearable.dat.core.Wearables
import com.meta.wearable.dat.core.types.Permission
import com.meta.wearable.dat.core.types.PermissionStatus
import com.meta.wearable.dat.core.types.RegistrationState
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch

/** Shows the live page from your computer and feeds it what the glasses see. */
class MainActivity : ComponentActivity() {
    private lateinit var status: TextView
    private lateinit var form: LinearLayout
    private lateinit var web: WebView
    private lateinit var field: EditText
    private var address: Address? = null
    private var computer: Computer? = null
    private var ready = false
    private val glasses by lazy { Glasses(lifecycleScope, ::say) { jpeg, at -> computer?.send(jpeg, at) } }

    private val phonePermissions = registerForActivityResult(RequestMultiplePermissions()) { given ->
        if (given.values.all { it }) begin() else say(getString(R.string.need_permissions))
    }
    private val glassesPermission = registerForActivityResult(Wearables.RequestPermissionContract()) { result ->
        if (result.getOrDefault(PermissionStatus.Denied) == PermissionStatus.Granted) glasses.start()
        else say("The Meta AI app did not allow the camera")
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        build()
    }

    private fun build() {
        val pad = (20 * resources.displayMetrics.density).toInt()
        status = TextView(this).apply { textSize = 15f; setPadding(pad, pad / 2, pad, pad / 2); text = getString(R.string.hint) }
        field = EditText(this).apply {
            hint = getString(R.string.address)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine()
        }
        form = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
            addView(field, MATCH_PARENT, WRAP_CONTENT)
            addView(Button(context).apply { setText(R.string.open); setOnClickListener { connect() } }, MATCH_PARENT, WRAP_CONTENT)
        }
        web = WebView(this).apply { visibility = View.GONE }
        val all = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.TOP
            addView(status, MATCH_PARENT, WRAP_CONTENT)
            addView(form, MATCH_PARENT, WRAP_CONTENT)
            addView(web, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            setOnApplyWindowInsetsListener { v, insets ->
                val i = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
                v.setPadding(i.left, i.top, i.right, i.bottom)
                insets
            }
        }
        setContentView(all)
    }

    private fun connect() {
        address = Address.read(field.text.toString()) ?: return say(getString(R.string.bad_address))
        val need = arrayOf(BLUETOOTH_CONNECT, RECORD_AUDIO)
        if (need.all { checkSelfPermission(it) == PERMISSION_GRANTED }) begin() else phonePermissions.launch(need)
    }

    private fun begin() {
        val a = address ?: return
        if (!ready) {
            Wearables.initialize(this)
            ready = true
        }
        computer?.close()
        computer = Computer(a, ::say).also { it.open() }
        form.visibility = View.GONE
        show(a)
        lifecycleScope.launch {
            if (Wearables.registrationState.first() != RegistrationState.REGISTERED) {
                say("Allow this app in Meta AI, then come back")
                Wearables.startRegistration(this@MainActivity)
                Wearables.registrationState.first { it == RegistrationState.REGISTERED }
            }
            Wearables.checkPermissionStatus(Permission.CAMERA).fold(
                onSuccess = { if (it == PermissionStatus.Granted) glasses.start() else glassesPermission.launch(Permission.CAMERA) },
                onFailure = { error, _ -> say(error.description) },
            )
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun show(a: Address) {
        web.visibility = View.VISIBLE
        web.settings.javaScriptEnabled = true
        web.settings.mediaPlaybackRequiresUserGesture = false
        web.webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) {
                val ours = request.origin.host == a.host && request.origin.port == a.port
                val microphone = request.resources.filter { it == PermissionRequest.RESOURCE_AUDIO_CAPTURE }
                if (ours && microphone.isNotEmpty()) request.grant(microphone.toTypedArray()) else request.deny()
            }
        }
        web.webViewClient = object : WebViewClient() {
            override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) {
                val seen = error.certificate.x509Certificate?.let(::fingerprint)
                if (seen == a.fingerprint) handler.proceed()     // exactly the certificate on the computer's screen
                else {
                    handler.cancel()
                    say(getString(R.string.wrong_computer))
                }
            }

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) =
                request.url.host != a.host || request.url.port != a.port
        }
        web.loadUrl(a.page + "#live-glasses")
    }

    private fun say(text: String) = runOnUiThread { status.text = text }

    override fun onDestroy() {
        glasses.stop()
        computer?.close()
        web.destroy()
        super.onDestroy()
    }
}
