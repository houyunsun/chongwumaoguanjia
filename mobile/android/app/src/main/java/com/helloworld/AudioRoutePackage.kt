package cn.yhsun.catbutler

import android.content.Context
import android.media.AudioManager
import com.facebook.react.ReactPackage
import com.facebook.react.bridge.NativeModule
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.uimanager.ViewManager

class AudioRouteModule(context: ReactApplicationContext) : ReactContextBaseJavaModule(context) {
  private val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
  private var oldMode = AudioManager.MODE_NORMAL
  private var oldSpeaker = false
  private var started = false
  override fun getName() = "AudioRoute"
  @Suppress("DEPRECATION")
  @ReactMethod fun begin() {
    if (!started) { oldMode = audio.mode; oldSpeaker = audio.isSpeakerphoneOn; started = true }
    audio.mode = AudioManager.MODE_IN_COMMUNICATION
    audio.isSpeakerphoneOn = true
  }
  @Suppress("DEPRECATION")
  @ReactMethod fun end() {
    if (started) { audio.isSpeakerphoneOn = oldSpeaker; audio.mode = oldMode; started = false }
  }
}

class AudioRoutePackage : ReactPackage {
  override fun createNativeModules(context: ReactApplicationContext): List<NativeModule> = listOf(AudioRouteModule(context))
  override fun createViewManagers(context: ReactApplicationContext): List<ViewManager<*, *>> = emptyList()
}
