package com.example.cctvintercom

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.os.Build
import android.os.IBinder
import android.util.Log
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import kotlin.concurrent.thread
import kotlin.math.max

class AudioService : Service() {
    private val tag = "CCTVIntercom"
    @Volatile
    private var running = false
    private var mic: AudioRecord? = null
    private var speaker: AudioTrack? = null
    private var senderSocket: DatagramSocket? = null
    private var receiverSocket: DatagramSocket? = null
    private var senderThread: Thread? = null
    private var receiverThread: Thread? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (running) return START_NOT_STICKY
        val laptopIp = intent?.getStringExtra("ip") ?: return START_NOT_STICKY
        createNotification()
        running = true
        senderThread = thread(name = "mic-sender") { sendMic(laptopIp) }
        receiverThread = thread(name = "speaker-receiver") { receiveSpeaker() }
        return START_NOT_STICKY
    }

    private fun createNotification() {
        val channelId = "intercom_audio"
        val manager = getSystemService(NOTIFICATION_SERVICE) as NotificationManager
        manager.createNotificationChannel(
            NotificationChannel(channelId, "CCTV Intercom", NotificationManager.IMPORTANCE_LOW)
        )
        val notification = Notification.Builder(this, channelId)
            .setContentTitle("CCTV intercom active")
            .setContentText("Microphone and speaker streaming on local Wi-Fi")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .build()
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(10, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        } else {
            startForeground(10, notification)
        }
    }

    private fun sendMic(ip: String) {
        val sampleRate = 16000
        val bufferSize = max(
            AudioRecord.getMinBufferSize(
                sampleRate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT
            ),
            6400
        )
        try {
            val recorder = AudioRecord(
                MediaRecorder.AudioSource.MIC,
                sampleRate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                bufferSize
            )
            mic = recorder
            if (recorder.state != AudioRecord.STATE_INITIALIZED) {
                Log.e(tag, "Microphone initialization failed")
                return
            }
            val socket = DatagramSocket()
            senderSocket = socket
            val destination = InetAddress.getByName(ip)
            val audio = ByteArray(640)
            recorder.startRecording()
            Log.d(tag, "Phone microphone started")
            while (running) {
                val count = recorder.read(audio, 0, audio.size)
                if (count > 0) {
                    socket.send(DatagramPacket(audio, count, destination, 5005))
                }
            }
        } catch (e: Exception) {
            if (running) Log.e(tag, "Microphone streaming error", e)
        } finally {
            try { mic?.stop() } catch (_: Exception) {}
            mic?.release()
            mic = null
            senderSocket?.close()
            senderSocket = null
        }
    }

    private fun receiveSpeaker() {
        try {
            val sampleRate = 16000
            val min = AudioTrack.getMinBufferSize(
                sampleRate,
                AudioFormat.CHANNEL_OUT_MONO,
                AudioFormat.ENCODING_PCM_16BIT
            )
            val track = AudioTrack.Builder()
                .setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                )
                .setAudioFormat(
                    AudioFormat.Builder()
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setSampleRate(sampleRate)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .build()
                )
                .setBufferSizeInBytes(max(min, 6400))
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build()
            speaker = track
            val socket = DatagramSocket(5006)
            receiverSocket = socket
            socket.soTimeout = 1000
            val data = ByteArray(4096)
            track.setVolume(1.0f)
            track.play()
            while (running) {
                try {
                    val packet = DatagramPacket(data, data.size)
                    socket.receive(packet)
                    if (packet.length > 0) {
                        track.write(
                            packet.data,
                            packet.offset,
                            packet.length,
                            AudioTrack.WRITE_BLOCKING
                        )
                    }
                } catch (_: java.net.SocketTimeoutException) {
                }
            }
        } catch (e: Exception) {
            if (running) Log.e(tag, "Speaker playback error", e)
        } finally {
            receiverSocket?.close()
            receiverSocket = null
            try { speaker?.stop() } catch (_: Exception) {}
            speaker?.release()
            speaker = null
        }
    }

    override fun onDestroy() {
        running = false
        receiverSocket?.close()
        senderSocket?.close()
        try { mic?.stop() } catch (_: Exception) {}
        super.onDestroy()
    }
}
