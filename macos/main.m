#import <AppKit/AppKit.h>
int main(void) {
    @autoreleasepool {
        NSURL *command = [[NSBundle mainBundle] URLForResource:@"Start" withExtension:@"command"];
        if (command && [[NSWorkspace sharedWorkspace] openURL:command]) return 0;
        [NSApplication sharedApplication];
        NSAlert *alert = [[NSAlert alloc] init];
        alert.messageText = @"无法打开 Gemini 地区检测";
        alert.informativeText = @"请检查应用包是否完整，或从源码目录运行 Start.command。";
        [alert runModal];
        return 1;
    }
}
