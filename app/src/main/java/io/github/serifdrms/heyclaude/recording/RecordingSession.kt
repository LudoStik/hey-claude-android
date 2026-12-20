package io.github.serifdrms.heyclaude.recording

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.ToneGenerator
import android.net.Uri
import android.os.Build
import android.util.Log
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import java.util.concurrent.Executors
import kotlin.math.abs

/**
 * Records training clips for a personal wake word model.
 *
 * This is the only part of the app that writes audio to disk, and it only runs while the
 * recording screen is open and the user has pressed Start. The microphone is opened exactly
 * like the listener does (VOICE_RECOGNITION, 16 kHz mono), so the clips sound the way the
 * detector will hear the user later.
 *
 * Two modes:
 *  - series: beep, record one 2.5 s clip, pause, repeat until stopped. Hands-free, so the
 *    phone can be left across the room.
 *  - continuous: one long take (up to 10 minutes) of speech or background noise.
 */
class RecordingSession(context: Context) {

    enum class Phase { IDLE, GET_READY, SPEAK, PAUSE, RECORDING }

    enum class ClipQuality { OK, QUIET, CLIPPED }

    data class State(
        val phase: Phase = Phase.IDLE,
        /** Peak level of the last 80 ms, 0..1. */
        val level: Float = 0f,
        val elapsedMs: Long = 0,
        val savedThisSession: Int = 0,
        val lastQuality: ClipQuality? = null,
        val lastUri: Uri? = null,
        val error: String? = null,
    )

    private val appContext = context.applicationContext
    private val store = RecordingStore(appContext)
    private val saver = Executors.newSingleThreadExecutor()

    private val _state = MutableStateFlow(State())
    val state: StateFlow<State> = _state.asStateFlow()

    @Volatile private var running = false
    private var thread: Thread? = null

    val isRunning: Boolean get() = running

    fun count(category: RecordingCategory): Int = store.count(category)

    @Synchronized
    fun start(category: RecordingCategory, note: String) {
        if (running) return
        if (appContext.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            _state.update { it.copy(error = "RECORD_AUDIO not granted") }
            return
        }
        val record = openRecord() ?: return
        running = true
        _state.update { it.copy(error = null, lastQuality = null, elapsedMs = 0) }
        thread = Thread({
            try {
                if (category.isWakeWord) runSeries(record, category, note) else runContinuous(record, category, note)
            } catch (e: Throwable) {
                Log.e(TAG, "Recording failed", e)
                _state.update { it.copy(error = e.message ?: e.javaClass.simpleName) }
            } finally {
                running = false
                try {
                    record.stop()
                } catch (e: IllegalStateException) {
                    Log.w(TAG, "stop() on an inactive recorder", e)
                }
                record.release()
                _state.update { it.copy(phase = Phase.IDLE, level = 0f) }
            }
        }, "training-recorder").apply { start() }
    }

    /** Stops recording. A continuous take is saved; an unfinished series clip is dropped. */
    fun stop() {
        running = false
        thread?.join(2_000)
        thread = null
    }

    fun deleteLast() {
        val uri = _state.value.lastUri ?: return
        saver.execute {
            if (store.delete(uri)) {
                _state.update { it.copy(lastUri = null, lastQuality = null, savedThisSession = maxOf(0, it.savedThisSession - 1)) }
            }
        }
    }

    fun clearError() = _state.update { it.copy(error = null) }

    fun shutdown() {
        stop()
        saver.shutdown()
    }

    @SuppressLint("MissingPermission")
    private fun openRecord(): AudioRecord? {
        val format = AudioFormat.Builder()
            .setSampleRate(RecordingStore.SAMPLE_RATE)
            .setChannelMask(AudioFormat.CHANNEL_IN_MONO)
            .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
            .build()
        val minBuffer = AudioRecord.getMinBufferSize(
            RecordingStore.SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
        )
        val builder = AudioRecord.Builder()
            .setAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION)
            .setAudioFormat(format)
            // One second of headroom, so saving a clip never makes us drop audio.
            .setBufferSizeInBytes(maxOf(minBuffer, RecordingStore.SAMPLE_RATE * 2))
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) builder.setPrivacySensitive(false)

        val record = try {
            builder.build()
        } catch (e: Exception) {
            _state.update { it.copy(error = e.message ?: "AudioRecord failed") }
            return null
        }
        if (record.state != AudioRecord.STATE_INITIALIZED) {
            record.release()
            _state.update { it.copy(error = "AudioRecord failed to initialize") }
            return null
        }
        try {
            record.startRecording()
        } catch (e: Exception) {
            record.release()
            _state.update { it.copy(error = e.message ?: "startRecording failed") }
            return null
        }
        return record
    }

    /** Reads one 80 ms chunk; returns its peak level (0..1), or -1 when stopped. */
    private fun readChunk(record: AudioRecord, chunk: ShortArray): Float {
        var filled = 0
        while (filled < chunk.size) {
            if (!running) return -1f
            val n = record.read(chunk, filled, chunk.size - filled)
            if (n < 0) throw IllegalStateException("AudioRecord.read returned $n")
            filled += n
        }
        var peak = 0
        for (s in chunk) {
            val a = abs(s.toInt())
            if (a > peak) peak = a
        }
        val level = peak / 32768f
        _state.update { it.copy(level = level) }
        return level
    }

    private fun runSeries(record: AudioRecord, category: RecordingCategory, note: String) {
        val chunk = ShortArray(CHUNK)
        val clipSamples = RecordingStore.SAMPLE_RATE * CLIP_MS / 1000
        val tone = try {
            ToneGenerator(AudioManager.STREAM_MUSIC, 70)
        } catch (e: RuntimeException) {
            null // No beep is better than no recording.
        }
        try {
            while (running) {
                // Beep, then let it fade before the clip starts.
                _state.update { it.copy(phase = Phase.GET_READY) }
                tone?.startTone(ToneGenerator.TONE_PROP_BEEP, BEEP_MS)
                if (!skip(record, chunk, READY_MS)) return

                _state.update { it.copy(phase = Phase.SPEAK) }
                val clip = ShortArray(clipSamples)
                var filled = 0
                while (filled < clipSamples) {
                    if (readChunk(record, chunk) < 0) return
                    val n = minOf(chunk.size, clipSamples - filled)
                    chunk.copyInto(clip, filled, 0, n)
                    filled += n
                }
                save(clip, clipSamples, category, note)

                _state.update { it.copy(phase = Phase.PAUSE) }
                if (!skip(record, chunk, PAUSE_MS)) return
            }
        } finally {
            tone?.release()
        }
    }

    private fun runContinuous(record: AudioRecord, category: RecordingCategory, note: String) {
        val chunk = ShortArray(CHUNK)
        val max = RecordingStore.SAMPLE_RATE * (MAX_CONTINUOUS_MS / 1000)
        val buffer = ShortArray(max)
        var filled = 0
        _state.update { it.copy(phase = Phase.RECORDING) }
        while (filled < max) {
            if (readChunk(record, chunk) < 0) break
            val n = minOf(chunk.size, max - filled)
            chunk.copyInto(buffer, filled, 0, n)
            filled += n
            _state.update { it.copy(elapsedMs = filled * 1000L / RecordingStore.SAMPLE_RATE) }
        }
        if (filled >= RecordingStore.SAMPLE_RATE) save(buffer, filled, category, note)
    }

    private fun skip(record: AudioRecord, chunk: ShortArray, ms: Int): Boolean {
        var left = RecordingStore.SAMPLE_RATE * ms / 1000
        while (left > 0) {
            if (readChunk(record, chunk) < 0) return false
            left -= chunk.size
        }
        return true
    }

    private fun save(samples: ShortArray, count: Int, category: RecordingCategory, note: String) {
        var peak = 0
        var clipped = 0
        for (i in 0 until count) {
            val a = abs(samples[i].toInt())
            if (a > peak) peak = a
            if (a >= CLIP_LEVEL) clipped++
        }
        val quality = when {
            clipped > CLIPPED_SAMPLES_LIMIT -> ClipQuality.CLIPPED
            peak < QUIET_LEVEL -> ClipQuality.QUIET
            else -> ClipQuality.OK
        }
        saver.execute {
            try {
                val uri = store.save(samples, count, category, note)
                _state.update {
                    it.copy(savedThisSession = it.savedThisSession + 1, lastUri = uri, lastQuality = quality)
                }
            } catch (e: Exception) {
                Log.e(TAG, "Could not save a clip", e)
                _state.update { it.copy(error = e.message ?: "save failed") }
            }
        }
    }

    private companion object {
        const val TAG = "RecordingSession"
        const val CHUNK = 1280
        const val BEEP_MS = 150
        const val READY_MS = 600
        const val CLIP_MS = 2_500
        const val PAUSE_MS = 1_500
        const val MAX_CONTINUOUS_MS = 10 * 60 * 1000
        const val CLIP_LEVEL = 32_000
        const val CLIPPED_SAMPLES_LIMIT = 16
        const val QUIET_LEVEL = 650 // about -34 dBFS
    }
}
