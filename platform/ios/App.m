#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>
#import "Host.h"

@interface OrdivaApp : UIResponder <UIApplicationDelegate, WKNavigationDelegate>
@property(strong, nonatomic) UIWindow *window;
@property(strong, nonatomic) NSURL *entry;
@end

@implementation OrdivaApp

- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options {
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    UIViewController *root = [UIViewController new];
    self.window.rootViewController = root;
    root.view.backgroundColor = UIColor.blackColor;
    [self.window makeKeyAndVisible];

    WKWebView *view = [[WKWebView alloc] initWithFrame:CGRectZero];
    view.translatesAutoresizingMaskIntoConstraints = NO;
    view.navigationDelegate = self;
    [root.view addSubview:view];
    UILayoutGuide *area = root.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [view.topAnchor constraintEqualToAnchor:area.topAnchor],
        [view.bottomAnchor constraintEqualToAnchor:area.bottomAnchor],
        [view.leadingAnchor constraintEqualToAnchor:area.leadingAnchor],
        [view.trailingAnchor constraintEqualToAnchor:area.trailingAnchor]
    ]];

    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSURL *dir = [NSFileManager.defaultManager URLsForDirectory:NSApplicationSupportDirectory
                                                         inDomains:NSUserDomainMask].firstObject;
        char *link = dir ? OrdivaStart((char *)dir.path.fileSystemRepresentation) : NULL;
        NSURL *url = link ? [NSURL URLWithString:[NSString stringWithUTF8String:link]] : nil;
        free(link);
        dispatch_async(dispatch_get_main_queue(), ^{
            if (!url) {
                BOOL zh = [NSBundle.mainBundle.preferredLocalizations.firstObject hasPrefix:@"zh"];
                NSString *message = zh ? @"无法打开本机存档，请检查可用空间。"
                                       : @"Cannot open local saves. Check available storage.";
                NSString *page = [NSString stringWithFormat:@"<body style='font:40px system-ui'>%@</body>", message];
                [view loadHTMLString:page baseURL:nil];
                return;
            }
            self.entry = url;
            [view loadRequest:[NSURLRequest requestWithURL:url]];
        });
    });
    return YES;
}

- (void)webViewWebContentProcessDidTerminate:(WKWebView *)webView {
    if (self.entry) [webView loadRequest:[NSURLRequest requestWithURL:self.entry]];
}

@end

int main(int argc, char **argv) {
    @autoreleasepool {
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(OrdivaApp.class));
    }
}
