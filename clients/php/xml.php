<?php
declare(strict_types=1) ;

namespace Decline\Internal ;

/** @internal A provider XML element with names already resolved. */
final class XmlElement
{
    public array $children = [] ;
    public string $text = '' ;

    public function __construct(public string $localName, public string $namespaceURI)
    {
    }
}

/** @internal Reads Unicode XML 1.0 response bodies without shared libxml diagnostics. */
final class ResponseXml
{
    // XML 1.0 NameStartChar and the additional NameChar ranges, excluding colon.
    private const NAME_START = 'A-Z_a-z\x{C0}-\x{D6}\x{D8}-\x{F6}\x{F8}-\x{2FF}\x{370}-\x{37D}\x{37F}-\x{1FFF}'
        . '\x{200C}-\x{200D}\x{2070}-\x{218F}\x{2C00}-\x{2FEF}\x{3001}-\x{D7FF}\x{F900}-\x{FDCF}'
        . '\x{FDF0}-\x{FFFD}\x{10000}-\x{EFFFF}' ;
    private const NAME_CONTINUE = '\-.0-9\x{B7}\x{0300}-\x{036F}\x{203F}-\x{2040}' ;
    private const NCNAME = '[' . self::NAME_START . '][' . self::NAME_START . self::NAME_CONTINUE . ']*' ;
    private const QNAME = self::NCNAME . '(?::' . self::NCNAME . ')?' ;
    private const NAME = '[:' . self::NAME_START . '][:' . self::NAME_START . self::NAME_CONTINUE . ']*' ;
    private const XML_NAMESPACE = 'http://www.w3.org/XML/1998/namespace' ;
    private const XMLNS_NAMESPACE = 'http://www.w3.org/2000/xmlns/' ;

    private int $offset = 0 ;

    private function __construct(private string $input)
    {
    }

    public static function parse(string $input): ?XmlElement
    {
        $input = self::utf8($input) ;
        if ($input === null || preg_match('/[^\x{9}\x{A}\x{D}\x{20}-\x{D7FF}\x{E000}-\x{FFFD}\x{10000}-\x{10FFFF}]/u', $input) !== 0)
        {
            return null ;
        }
        return (new self(str_replace(["\r\n", "\r"], "\n", $input)))->document() ;
    }

    private static function utf8(string $input): ?string
    {
        $bom = substr($input, 0, 2) ;
        $start = substr($input, 0, 4) ;
        $hasBom = in_array($bom, ["\xFF\xFE", "\xFE\xFF"], true) ;
        if (!$hasBom && $start !== "<\0?\0" && $start !== "\0<\0?")
        {
            return str_starts_with($input, "\xEF\xBB\xBF") ? substr($input, 3) : $input ;
        }
        if (strlen($input) % 2 !== 0 || !function_exists('iconv'))
        {
            return null ;
        }
        $littleEndian = $bom === "\xFF\xFE" || $start === "<\0?\0" ;
        set_error_handler(static fn () => true, E_NOTICE | E_WARNING) ;
        try
        {
            $encoding = $littleEndian ? 'UTF-16LE' : 'UTF-16BE' ;
            $bytes = $hasBom ? substr($input, 2) : $input ;

            $output = iconv($encoding, 'UTF-8', $bytes) ;
            return $output === false ? null : $output ;
        }
        finally
        {
            restore_error_handler() ;
        }
    }

    private function take(string $pattern): ?array
    {
        if (preg_match($pattern, $this->input, $match, PREG_UNMATCHED_AS_NULL, $this->offset) !== 1)
        {
            return null ;
        }
        $this->offset += strlen($match[0]) ;
        return $match ;
    }

    private function startsWith(string $prefix): bool
    {
        return substr_compare($this->input, $prefix, $this->offset, strlen($prefix)) === 0 ;
    }

    private function delimited(string $opening, string $closing): string
    {
        $start = $this->offset + strlen($opening) ;
        $end = strpos($this->input, $closing, $start) ;
        if ($end === false)
        {
            throw new \UnexpectedValueException('Unclosed XML content') ;
        }
        $this->offset = $end + strlen($closing) ;
        return substr($this->input, $start, $end - $start) ;
    }

    private function document(): ?XmlElement
    {
        $this->take(<<<'REGEX'
            /\G<\?xml[ \t\n]+version[ \t\n]*=[ \t\n]*(['"])1\.0\1(?:[ \t\n]+encoding[ \t\n]*=[ \t\n]*(['"])[A-Za-z][A-Za-z0-9._-]*\2)?(?:[ \t\n]+standalone[ \t\n]*=[ \t\n]*(['"])(?:yes|no)\3)?[ \t\n]*\?>/
            REGEX) ;
        $root = null ;
        $stack = [] ;
        $length = strlen($this->input) ;
        while ($this->offset < $length)
        {
            $parent = $stack ? $stack[array_key_last($stack)] : null ;
            if ($this->input[$this->offset] !== '<')
            {
                $text = $this->take('/\G[^<]+/')[0] ;
                if ($parent === null)
                {
                    if (trim($text, " \t\n") !== '')
                    {
                        return null ;
                    }
                }
                else
                {
                    if (str_contains($text, ']]>'))
                    {
                        return null ;
                    }
                    $parent['node']->text .= self::decodeReferences($text) ;
                }
            }
            elseif ($this->startsWith('<!--'))
            {
                $comment = $this->delimited('<!--', '-->') ;
                if (str_contains($comment, '--') || str_ends_with($comment, '-'))
                {
                    return null ;
                }
            }
            elseif ($this->startsWith('<?'))
            {
                $instruction = $this->delimited('<?', '?>') ;
                if (!preg_match('/\A(' . self::NAME . ')(?:[ \t\n].*)?\z/su', $instruction, $parts)
                    || strcasecmp($parts[1], 'xml') === 0)
                {
                    return null ;
                }
            }
            elseif ($this->startsWith('<![CDATA['))
            {
                if ($parent === null)
                {
                    return null ;
                }
                $parent['node']->text .= $this->delimited('<![CDATA[', ']]>') ;
            }
            elseif ($this->startsWith('</'))
            {
                $closing = $this->take('/\G<\/(' . self::QNAME . ')[ \t\n]*>/u') ;
                if ($parent === null || $closing === null || $parent['name'] !== $closing[1])
                {
                    return null ;
                }
                array_pop($stack) ;
            }
            else
            {
                // DOCTYPE and all other declarations are outside the response contract.
                $name = $this->take('/\G<(' . self::QNAME . ')/u') ;
                if ($name === null || ($parent === null && $root !== null))
                {
                    return null ;
                }
                [$node, $namespaces, $closed] = $this->element($name[1], $parent['namespaces'] ?? ['xml' => self::XML_NAMESPACE]) ;
                if ($parent === null)
                {
                    $root = $node ;
                }
                else
                {
                    $parent['node']->children[] = $node ;
                }
                if (!$closed)
                {
                    $stack[] = ['name' => $name[1], 'namespaces' => $namespaces, 'node' => $node] ;
                }
            }
        }
        return $stack ? null : $root ;
    }

    private function element(string $name, array $namespaces): array
    {
        $attributes = [] ;
        $pattern = '/\G[ \t\n]+(' . self::QNAME . ")[ \t\n]*=[ \t\n]*(?:\"([^\"<]*)\"|'([^'<]*)')/u" ;
        while (($attribute = $this->take($pattern)) !== null)
        {
            if (array_key_exists($attribute[1], $attributes))
            {
                throw new \UnexpectedValueException('Duplicate XML attribute') ;
            }
            $value = str_replace(["\t", "\n"], ' ', $attribute[2] ?? $attribute[3]) ;
            $attributes[$attribute[1]] = self::decodeReferences($value) ;
        }
        $end = $this->take('/\G[ \t\n]*(\/?)>/') ;
        if ($end === null)
        {
            throw new \UnexpectedValueException('Unclosed XML tag') ;
        }
        foreach ($attributes as $attribute => $uri)
        {
            if ($attribute === 'xmlns')
            {
                $namespaces[''] = self::namespaceDeclaration('', $uri) ;
            }
            elseif (str_starts_with($attribute, 'xmlns:'))
            {
                $prefix = substr($attribute, 6) ;
                $namespaces[$prefix] = self::namespaceDeclaration($prefix, $uri) ;
            }
        }
        $expanded = [] ;
        foreach ($attributes as $attribute => $value)
        {
            if ($attribute === 'xmlns' || str_starts_with($attribute, 'xmlns:'))
            {
                continue ;
            }
            [$uri, $local] = self::expandedName($attribute, $namespaces, false) ;
            $key = $uri . "\0" . $local ;
            if (isset($expanded[$key]))
            {
                throw new \UnexpectedValueException('Duplicate XML attribute') ;
            }
            $expanded[$key] = true ;
        }
        [$uri, $local] = self::expandedName($name, $namespaces, true) ;
        return [new XmlElement($local, $uri), $namespaces, $end[1] === '/'] ;
    }

    private static function expandedName(string $name, array $namespaces, bool $element): array
    {
        $parts = explode(':', $name, 2) ;
        if (count($parts) === 1)
        {
            return [$element ? ($namespaces[''] ?? '') : '', $name] ;
        }
        [$prefix, $local] = $parts ;
        if (!isset($namespaces[$prefix]))
        {
            throw new \UnexpectedValueException('Unknown XML namespace prefix') ;
        }
        return [$namespaces[$prefix], $local] ;
    }

    private static function namespaceDeclaration(string $prefix, string $uri): string
    {
        if ($prefix === 'xmlns' || $uri === self::XMLNS_NAMESPACE || ($prefix !== '' && $uri === '')
            || (($prefix === 'xml') !== ($uri === self::XML_NAMESPACE)))
        {
            throw new \UnexpectedValueException('Invalid XML namespace') ;
        }
        return $uri ;
    }

    private static function decodeReferences(string $value): string
    {
        if (preg_match('/&(?!(?:amp|lt|gt|apos|quot|#[0-9]+|#x[0-9A-Fa-f]+);)/', $value))
        {
            throw new \UnexpectedValueException('Unsupported XML reference') ;
        }
        $decoded = preg_replace_callback('/&[^;]+;/', static function (array $match): string
        {
            $entity = $match[0] ;
            $decoded = html_entity_decode($entity, ENT_XML1 | ENT_QUOTES, 'UTF-8') ;
            if ($decoded === $entity)
            {
                throw new \UnexpectedValueException('Invalid XML reference') ;
            }
            return $decoded ;
        }, $value) ;
        if ($decoded === null)
        {
            throw new \UnexpectedValueException('Invalid XML character data') ;
        }
        return $decoded ;
    }
}
