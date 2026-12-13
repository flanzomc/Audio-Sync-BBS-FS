package com.flanzomc.audiosync.mixin;

import com.flanzomc.audiosync.BbsBridge;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Pseudo
@Mixin(targets = "mchorse.bbs_mod.ui.utility.audio.UIAudioEditor", remap = false)
public abstract class AudioEditorMixin {
    @Inject(method = "render", at = @At("HEAD"), remap = false)
    private void audioSync$poll(CallbackInfo ci) { BbsBridge.poll(this); }
    @Inject(method = "setup", at = @At("HEAD"), remap = false)
    private void audioSync$reset(CallbackInfo ci) { BbsBridge.reset(this); }
}
