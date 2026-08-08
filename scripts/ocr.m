#import <AppKit/AppKit.h>
#import <Foundation/Foundation.h>
#import <Vision/Vision.h>

static void Fail(NSString *message, int code) {
    fprintf(stderr, "%s\n", message.UTF8String);
    exit(code);
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc < 2) {
            Fail(@"Usage: local_ocr [--json] <image-path>", 2);
        }
        BOOL jsonMode = NO;
        NSString *imagePath = nil;
        for (int index = 1; index < argc; index++) {
            NSString *argument = [NSString stringWithUTF8String:argv[index]];
            if ([argument isEqualToString:@"--json"]) {
                jsonMode = YES;
            } else {
                imagePath = argument;
            }
        }
        if (!imagePath) {
            Fail(@"缺少图片路径", 2);
        }

        NSImage *image = [[NSImage alloc] initWithContentsOfFile:imagePath];
        CGImageRef cgImage = [image CGImageForProposedRect:NULL context:nil hints:nil];
        if (!image || !cgImage) {
            Fail([NSString stringWithFormat:@"无法读取图片：%@", imagePath], 1);
        }

        VNRecognizeTextRequest *request = [[VNRecognizeTextRequest alloc] init];
        request.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
        request.usesLanguageCorrection = YES;
        request.recognitionLanguages = @[@"zh-Hans", @"zh-Hant", @"en-US"];
        request.minimumTextHeight = 0.008;

        NSError *error = nil;
        VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:cgImage options:@{}];
        if (![handler performRequests:@[request] error:&error]) {
            Fail([NSString stringWithFormat:@"OCR执行失败：%@", error.localizedDescription], 1);
        }

        NSArray<VNRecognizedTextObservation *> *observations = [request.results sortedArrayUsingComparator:^NSComparisonResult(VNRecognizedTextObservation *left, VNRecognizedTextObservation *right) {
            CGFloat vertical = fabs(CGRectGetMidY(left.boundingBox) - CGRectGetMidY(right.boundingBox));
            if (vertical > 0.012) {
                return CGRectGetMidY(left.boundingBox) > CGRectGetMidY(right.boundingBox) ? NSOrderedAscending : NSOrderedDescending;
            }
            return CGRectGetMinX(left.boundingBox) < CGRectGetMinX(right.boundingBox) ? NSOrderedAscending : NSOrderedDescending;
        }];

        NSMutableArray *lines = [NSMutableArray array];
        NSMutableArray *plainLines = [NSMutableArray array];
        for (VNRecognizedTextObservation *observation in observations) {
            VNRecognizedText *candidate = [[observation topCandidates:1] firstObject];
            if (!candidate) continue;
            CGRect rect = observation.boundingBox;
            [plainLines addObject:candidate.string];
            [lines addObject:@{
                @"text": candidate.string,
                @"confidence": @(candidate.confidence),
                @"bbox": @{
                    @"x": @(rect.origin.x), @"y": @(rect.origin.y),
                    @"width": @(rect.size.width), @"height": @(rect.size.height)
                }
            }];
        }

        if (jsonMode) {
            NSData *data = [NSJSONSerialization dataWithJSONObject:@{@"lines": lines} options:0 error:&error];
            if (!data) {
                Fail([NSString stringWithFormat:@"无法生成OCR JSON：%@", error.localizedDescription], 1);
            }
            fwrite(data.bytes, 1, data.length, stdout);
            fputc('\n', stdout);
        } else {
            printf("%s\n", [[plainLines componentsJoinedByString:@"\n"] UTF8String]);
        }
    }
    return 0;
}
