#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>
#import "Host.h"

@interface OrdivaApp : UIResponder <UIApplicationDelegate, WKUIDelegate, WKNavigationDelegate>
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
    view.UIDelegate = self;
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
                [view loadHTMLString:@"<body style='font:40px system-ui'>无法打开本机存档，请检查可用空间。</body>" baseURL:nil];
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

- (void)webView:(WKWebView *)view runJavaScriptConfirmPanelWithMessage:(NSString *)message
  initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(BOOL))reply {
    UIAlertController *prompt = [UIAlertController alertControllerWithTitle:@"Ordiva" message:message
                                                             preferredStyle:UIAlertControllerStyleAlert];
    [prompt addAction:[UIAlertAction actionWithTitle:@"取消" style:UIAlertActionStyleCancel
                                             handler:^(UIAlertAction *action){ reply(NO); }]];
    [prompt addAction:[UIAlertAction actionWithTitle:@"确认" style:UIAlertActionStyleDefault
                                             handler:^(UIAlertAction *action){ reply(YES); }]];
    [self.window.rootViewController presentViewController:prompt animated:YES completion:nil];
}
@end

int main(int argc, char **argv) {
    @autoreleasepool {
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(OrdivaApp.class));
    }
}
