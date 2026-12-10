PROFILE = {'title': '烛页纸档·透印水印归并',
 'direction': '镜像透印相似召回与对照确认',
 'summary': '纸档修复小组用透光台核对跨来源纸样的模具水印。毛布面转录需要镜像，线距差异和独立图像出处会改变可比性。',
 'object': '手工纸的水印透印角度、纹样、链线间距与勘验结论',
 'outcome': '附镜像比对、毫米差和勘验取舍的独立纸模同源候选',
 'workflow': ['按馆藏号读取纸样。',
              '将正反面字符转换成统一阅读方向。',
              '检出线距与纹样均合格的独立影像。',
              '录入签字对照单排除误配。',
              '下一次检索带上更新后的对照依据。']}

RECORDS = [{'id': 'WP-10',
  'kind': 'imprint',
  'relief': 'wire',
  'marks': 'NAV',
  'spacing_mm': 28,
  'motifs': ['tower', 'dot'],
  'source': 'LIGHT-10'},
 {'id': 'WP-11',
  'kind': 'imprint',
  'relief': 'felt',
  'marks': 'ＶＡＮ',
  'spacing_mm': 28,
  'motifs': ['tower', 'dot'],
  'source': 'LIGHT-11'},
 {'id': 'WP-12',
  'kind': 'imprint',
  'relief': 'wire',
  'marks': 'NAV',
  'spacing_mm': 31,
  'motifs': ['tower'],
  'source': 'LIGHT-12'},
 {'id': 'WP-13',
  'kind': 'imprint',
  'relief': 'wire',
  'marks': 'NAV',
  'spacing_mm': 40,
  'motifs': ['tower', 'dot'],
  'source': 'LIGHT-13'},
 {'id': 'WP-14',
  'kind': 'imprint',
  'relief': 'wire',
  'marks': 'VAN',
  'spacing_mm': 28,
  'motifs': ['tower', 'dot'],
  'source': 'LIGHT-14'},
 {'id': 'WP-15',
  'kind': 'imprint',
  'relief': 'wire',
  'marks': 'NAV',
  'spacing_mm': True,
  'motifs': ['tower', 'dot'],
  'source': 'LIGHT-15'},
 {'id': 'WP-16',
  'kind': 'imprint',
  'relief': 'wire',
  'marks': 'NAV',
  'spacing_mm': 28,
  'motifs': ['tower', 'dot'],
  'source': 'LIGHT-10'}]

POLICY = {'spacing_margin': 3}

OTHER_POLICY = {'spacing_margin': 4}

DEMOS = [({'sheet': 'WP-10'}, 'WP-11'), ({'sheet': 'WP-11'}, 'WP-10'), ({'sheet': 'WP-15'}, None)]

COMMANDS = {'record_comparison': '录入双纸样对照片。', 'correct_spacing': '更正原勘验线距。'}


WALKTHROUGH = {'dirty_status': 200, 'dirty_items': 0, 'expected_top': 'WP-12'}
