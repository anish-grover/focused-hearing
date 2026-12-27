package app.focusedhearing.glasses

import android.graphics.ImageFormat
import android.graphics.Rect
import android.graphics.YuvImage
import android.os.SystemClock
import com.meta.wearable.dat.camera.Camera
import com.meta.wearable.dat.camera.addCamera
import com.meta.wearable.dat.camera.types.StreamConfiguration
import com.meta.wearable.dat.camera.types.VideoFrame
import com.meta.wearable.dat.camera.types.VideoQuality
import com.meta.wearable.dat.core.Wearables
import com.meta.wearable.dat.core.selectors.AutoDeviceSelector
import com.meta.wearable.dat.core.session.DeviceSession
import com.meta.wearable.dat.core.session.DeviceSessionState
import java.io.ByteArrayOutputStream
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.launch

/** The camera in the glasses, through Meta's Wearables Device Access Toolkit. Pictures only: no photo is ever saved. */
class Glasses(private val scope: CoroutineScope, private val say: (String) -> Unit, private val picture: (ByteArray, Long) -> Unit) {
    private var session: DeviceSession? = null
    private var camera: Camera? = null
    private val jobs = mutableListOf<Job>()

    fun start() {
        if (session != null) return
        Wearables.createSession(AutoDeviceSelector()).fold(
            onSuccess = { s ->
                session = s
                jobs += scope.launch { s.errors.collect { say(it.description) } }
                jobs += scope.launch {
                    s.state.collect { state ->
                        when (state) {
                            DeviceSessionState.STARTED -> if (camera == null) look(s) else say("Glasses connected")
                            DeviceSessionState.PAUSED -> say("Glasses paused. Tap them to go on")
                            DeviceSessionState.STOPPED -> stop()
                            else -> Unit
                        }
                    }
                }
                s.start()
            },
            onFailure = { error, _ -> say(error.description) },
        )
    }

    private fun look(s: DeviceSession) {
        // 24 pictures a second is what lip reading needs; a smaller picture arrives cleaner over Bluetooth.
        s.addCamera(StreamConfiguration(videoQuality = VideoQuality.MEDIUM, frameRate = 24)).fold(
            onSuccess = { c ->
                camera = c
                jobs += scope.launch { c.stream.errorStream.collect { say(it.description) } }
                jobs += scope.launch(Dispatchers.Default) {
                    c.stream.videoStream.conflate().collect { frame ->
                        val arrived = SystemClock.elapsedRealtimeNanos()
                        if (!frame.isCompressed) picture(jpeg(frame), arrived)
                    }
                }
                c.stream.start().fold(onSuccess = { say("Glasses connected") }, onFailure = { error, _ -> say(error.description) })
            },
            onFailure = { error, _ -> say(error.description) },
        )
    }

    fun stop() {
        val s = session ?: return
        session = null
        jobs.forEach { it.cancel() }
        jobs.clear()
        camera?.stop()
        camera = null
        s.stop()
        say("Glasses disconnected")
    }

    companion object {
        /** I420 (all Y, then U, then V) to the NV21 layout (Y, then V and U in turn) that Android's JPEG writer takes. */
        fun nv21(i420: ByteArray, width: Int, height: Int): ByteArray {
            val y = width * height
            val quarter = y / 4
            val out = i420.copyOf(y + quarter * 2)
            for (i in 0 until quarter) {
                out[y + 2 * i] = i420[y + quarter + i]
                out[y + 2 * i + 1] = i420[y + i]
            }
            return out
        }

        fun jpeg(f: VideoFrame): ByteArray {
            val b = f.buffer.duplicate().apply { rewind() }
            val raw = ByteArray(b.remaining()).also { b.get(it) }
            return ByteArrayOutputStream(120_000).also {
                YuvImage(nv21(raw, f.width, f.height), ImageFormat.NV21, f.width, f.height, null)
                    .compressToJpeg(Rect(0, 0, f.width, f.height), 85, it)
            }.toByteArray()
        }
    }
}
