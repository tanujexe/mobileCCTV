package com.example.cctvintercom

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView

class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(32, 48, 32, 32)
        }

        val ip = EditText(this).apply {
            setSingleLine(true)
            hint = "Laptop IP address"
            setText("192.168.29.64")
        }
        val status = TextView(this).apply { text = "Intercom ready" }
        val start = Button(this).apply { text = "START MICROPHONE" }
        val stop = Button(this).apply { text = "STOP MICROPHONE" }

        layout.addView(ip)
        layout.addView(start)
        layout.addView(stop)
        layout.addView(status)
        setContentView(layout)

        val needed = mutableListOf(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) {
            needed.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        val missing = needed.filter {
            checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            requestPermissions(missing.toTypedArray(), 100)
        }

        start.setOnClickListener {
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 100)
                return@setOnClickListener
            }
            val intent = Intent(this, AudioService::class.java)
                .putExtra("ip", ip.text.toString().trim())
            startForegroundService(intent)
            status.text = "Intercom started"
        }

        stop.setOnClickListener {
            stopService(Intent(this, AudioService::class.java))
            status.text = "Intercom stopped"
        }
    }
}
