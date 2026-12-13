package com.flanzomc.audiosync.mixin;

import com.flanzomc.audiosync.BbsBridge;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Pseudo
@Mixin(targets = "mchorse.bbs_mod.ui.utility.audio.UIAudioEditorPanel", remap = false)
public abstract class AudioPanelMixin {
    @Inject(method = "<init>", at = @At("RETURN"), remap = false)
    private void audioSync$attach(CallbackInfo ci) { BbsBridge.attach(this); }
}
