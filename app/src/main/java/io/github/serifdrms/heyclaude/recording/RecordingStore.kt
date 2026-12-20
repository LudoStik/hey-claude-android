package io.github.serifdrms.heyclaude.recording

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** What a recording is used for. The folder name is what the training scripts look for. */
enum class RecordingCategory(val folder: String, val isWakeWord: Boolean) {
    /** "Hey Claude", used to train the model. */
    WAKE_WORD("hey_claude", true),

    /** "Hey Claude", kept aside to measure the model honestly. Never used for training. */
    WAKE_WORD_TEST("hey_claude_test", true),

    /** Normal speech without the wake word (negative examples). */
    SPEECH("parole", false),

    /** Background noise: TV, music, street, kitchen... (negative examples). */
    NOISE("bruit", false),
}

/**
 * Writes 16 kHz mono 16-bit WAV files to Download/HeyClaude/<category>/ through MediaStore.
 *
 * MediaStore needs no storage permission on Android 10+ for files the app creates itself,
 * and the Download folder is reachable over USB and from the phone's file manager, unlike
 * Android/data. Nothing here touches the network.
 */
class RecordingStore(context: Context) {

    private val resolver = context.applicationContext.contentResolver

    fun save(samples: ShortArray, count: Int, category: RecordingCategory, note: String): Uri {
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss_SSS", Locale.US).format(Date())
        val cleanNote = note.trim().lowercase(Locale.ROOT)
            .replace(Regex("[^a-z0-9]+"), "-").trim('-').take(24)
        val name = listOf(category.folder, cleanNote, stamp).filter { it.isNotEmpty() }.joinToString("_") + ".wav"

        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, name)
            put(MediaStore.MediaColumns.MIME_TYPE, "audio/wav")
            put(MediaStore.MediaColumns.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/$ROOT/${category.folder}")
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
            ?: throw IOException("Could not create $name")
        try {
            resolver.openOutputStream(uri)?.use { it.write(toWav(samples, count)) }
                ?: throw IOException("Could not open $name")
            values.clear()
            values.put(MediaStore.MediaColumns.IS_PENDING, 0)
            resolver.update(uri, values, null, null)
        } catch (e: Exception) {
            resolver.delete(uri, null, null)
            throw e
        }
        return uri
    }

    fun delete(uri: Uri): Boolean = try {
        resolver.delete(uri, null, null) > 0
    } catch (e: Exception) {
        false
    }

    /** Files of [category] this app has saved (and that still exist), or -1 if unknown. */
    fun count(category: RecordingCategory): Int = try {
        resolver.query(
            MediaStore.Downloads.EXTERNAL_CONTENT_URI,
            arrayOf(MediaStore.MediaColumns._ID),
            "${MediaStore.MediaColumns.RELATIVE_PATH} = ?",
            arrayOf("${Environment.DIRECTORY_DOWNLOADS}/$ROOT/${category.folder}/"),
            null,
        )?.use { it.count } ?: -1
    } catch (e: Exception) {
        -1
    }

    companion object {
        const val ROOT = "HeyClaude"
        const val SAMPLE_RATE = 16_000

        fun toWav(samples: ShortArray, count: Int): ByteArray {
            val dataBytes = count * 2
            val out = ByteArrayOutputStream(44 + dataBytes)
            val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
                put("RIFF".toByteArray(Charsets.US_ASCII))
                putInt(36 + dataBytes)
                put("WAVE".toByteArray(Charsets.US_ASCII))
                put("fmt ".toByteArray(Charsets.US_ASCII))
                putInt(16)                  // PCM header size
                putShort(1)                 // PCM
                putShort(1)                 // mono
                putInt(SAMPLE_RATE)
                putInt(SAMPLE_RATE * 2)     // byte rate
                putShort(2)                 // block align
                putShort(16)                // bits per sample
                put("data".toByteArray(Charsets.US_ASCII))
                putInt(dataBytes)
            }
            out.write(header.array())
            val body = ByteBuffer.allocate(dataBytes).order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until count) body.putShort(samples[i])
            out.write(body.array())
            return out.toByteArray()
        }
    }
}
